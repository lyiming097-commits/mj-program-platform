from __future__ import annotations

import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from procurement_intelligence_api import lecai
from procurement_intelligence_api.attachment_text import AttachmentTextFetcher, append_attachment_text
from procurement_intelligence_api.content_fetch import (
    PublicSourceBrowser,
    PublicSourceFetcher,
    extract_source_urls,
    is_code_like_source_content,
)
from procurement_intelligence_api.models import ProcurementAnnouncement


def _persist_content_result(
    item: ProcurementAnnouncement,
    *,
    raw_content: str = "",
    content: str = "",
    content_complete: bool = False,
    attempted_on: date | None = None,
) -> None:
    updates = {}
    if raw_content:
        updates["source_content_raw"] = raw_content
    if (
        content
        and not lecai.has_unresolved_private_chars(content)
        and not is_code_like_source_content(content)
    ):
        fetched_at = timezone.now()
        updates.update({
            "content": content,
            "content_is_full": content_complete,
            "content_fetched_at": fetched_at if content_complete else None,
            "updated_at": fetched_at,
        })
    target = ProcurementAnnouncement.objects.filter(announcement_id=item.announcement_id)
    if attempted_on is not None:
        updates["content_backfill_attempted_on"] = attempted_on
        target = target.filter(content="", content_backfill_attempted_on__lt=attempted_on)
    if updates:
        target.update(**updates)


def _random_sleep_seconds(minimum: float, maximum: float) -> float:
    return random.uniform(minimum, maximum)


def _local_date_changed(started_on, now=None) -> bool:
    return timezone.localdate(now) != started_on


class LecaiDetailSessionUnavailable(lecai.LecaiError):
    pass


def _fetch_detail_with_auth_retry(detail_browser, announcement_id: str) -> tuple[dict, bool]:
    try:
        return detail_browser.announcement_detail(announcement_id), False
    except Exception as exc:
        if not lecai.is_auth_expired_error(exc):
            raise
        try:
            detail_browser.relogin()
        except Exception as relogin_exc:
            raise LecaiDetailSessionUnavailable(
                f"乐采重新登录失败：{relogin_exc}"
            ) from relogin_exc
        try:
            return detail_browser.announcement_detail(announcement_id), True
        except Exception as retry_exc:
            if lecai.is_auth_expired_error(retry_exc):
                raise LecaiDetailSessionUnavailable(
                    f"乐采重新登录后会话仍失效：{retry_exc}"
                ) from retry_exc
            raise


class Command(BaseCommand):
    help = "Backfill complete procurement announcement bodies from Lecai's detail API."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="最多补全条数，0 表示全部")
        parser.add_argument("--sleep", type=float, default=0.5, help="每条详情请求后的等待秒数")
        parser.add_argument(
            "--sleep-max",
            type=float,
            default=None,
            help="随机等待的最大秒数；设置后每条在 --sleep 与该值之间随机等待",
        )
        parser.add_argument("--timeout", type=float, default=30)
        parser.add_argument("--base-url", default=lecai.BASE_URL)
        parser.add_argument("--announcement-id", action="append")
        parser.add_argument(
            "--refresh",
            action="store_true",
            help="重新抓取已经标记为完整的正文，并补提附件文本",
        )
        parser.add_argument(
            "--empty-only",
            action="store_true",
            help="只处理正文为空的公告",
        )
        parser.add_argument(
            "--stop-on-date-change",
            action="store_true",
            help="北京时间跨到次日后结束本轮，给次日列表同步释放乐采会话",
        )
        parser.add_argument(
            "--scheduled-date",
            type=date.fromisoformat,
            help="按指定的北京时间日期执行一个空正文批次，当天已尝试的记录留到后续日期重试",
        )

    def handle(self, *args, **options):
        scheduled_date = options["scheduled_date"]
        started_on = scheduled_date or timezone.localdate()
        stop_on_date_change = scheduled_date is not None or options["stop_on_date_change"]
        limit = max(0, int(options["limit"] or 0))
        if scheduled_date is not None:
            if not options["empty_only"] or not limit:
                raise CommandError("定时批次要求 --empty-only 和正数 --limit")
            if _local_date_changed(started_on):
                self.stdout.write("正文补全批次状态 done")
                return

        rows = ProcurementAnnouncement.objects.all()
        if options["empty_only"]:
            rows = rows.filter(content="")
        elif not options["refresh"]:
            rows = rows.filter(content_is_full=False)
        rows = rows.order_by("-released_time", "announcement_id")
        announcement_ids = [str(value).strip() for value in (options.get("announcement_id") or []) if str(value).strip()]
        if announcement_ids:
            rows = rows.filter(announcement_id__in=announcement_ids)
        rows = rows.only("announcement_id", "title", "announcement_url")
        if scheduled_date is not None:
            rows = rows.filter(content_backfill_attempted_on__lt=scheduled_date).order_by(
                "content_backfill_attempted_on", "-released_time", "announcement_id",
            )
        selected = list(rows[:limit] if limit else rows)
        selected_count = len(selected)
        if not selected_count:
            self.stdout.write("没有需要补全的公告正文")
            if scheduled_date is not None:
                self.stdout.write("正文补全批次状态 done")
            return

        credential_path = os.getenv("LECAI_CREDENTIALS_FILE", "").strip()
        try:
            credentials = lecai.read_credentials(Path(credential_path) if credential_path else None)
        except Exception as exc:
            raise CommandError(f"乐采账号读取失败：{exc}") from exc

        sleep_min = max(0, float(options["sleep"] or 0))
        sleep_max_option = options.get("sleep_max")
        sleep_max = sleep_min if sleep_max_option is None else max(0, float(sleep_max_option))
        if sleep_max < sleep_min:
            sleep_min, sleep_max = sleep_max, sleep_min
        stopped_on_date_change = False
        lecai_completed = 0
        attachment_completed = 0
        source_completed = 0
        browser_source_completed = 0
        failed = 0
        detail_browser = None
        detail_browser_enabled = True
        source_browser = None
        source_browser_enabled = True
        source_fetcher = PublicSourceFetcher(float(options["timeout"] or 30))
        attachment_fetcher = AttachmentTextFetcher(float(options["timeout"] or 30))
        with ExitStack() as stack:
            persistence_executor = stack.enter_context(ThreadPoolExecutor(max_workers=1))
            stack.callback(
                lambda: persistence_executor.submit(connections.close_all).result()
            )
            try:
                detail_browser = stack.enter_context(lecai.LecaiDetailBrowser(
                    credentials,
                    options["base_url"],
                    float(options["timeout"] or 30),
                ))
            except Exception as exc:
                detail_browser_enabled = False
                self.stderr.write(f"乐采详情浏览器不可用，改用公告原文：{exc}")

            for index, item in enumerate(selected, start=1):
                if stop_on_date_change and _local_date_changed(started_on):
                    stopped_on_date_change = True
                    self.stdout.write("北京时间已跨到次日，本轮正文补全结束并释放乐采会话")
                    break
                content = ""
                content_complete = False
                detail = {}
                raw_content = ""
                if detail_browser is not None and detail_browser_enabled:
                    try:
                        detail, did_relogin = _fetch_detail_with_auth_retry(
                            detail_browser,
                            item.announcement_id,
                        )
                        if did_relogin:
                            self.stderr.write(
                                f"乐采会话失效，重新登录后继续：{item.announcement_id}"
                            )
                        raw_content = lecai.extract_raw_content(detail)
                        content = lecai.extract_clean_fields(detail)["content"]
                        if not content:
                            raise lecai.LecaiError("乐采详情没有返回正文")
                        if lecai.has_unresolved_private_chars(content):
                            content = ""
                            raise lecai.LecaiError("乐采详情仍包含未识别的加密字形")
                        if is_code_like_source_content(content):
                            content = ""
                            raise lecai.LecaiError("乐采详情返回的是网页脚本，不是公告正文")
                        content, attachments_complete, attachment_count, attachment_errors = append_attachment_text(
                            content,
                            detail,
                            attachment_fetcher,
                        )
                        content_complete = attachments_complete
                        if attachments_complete:
                            lecai_completed += 1
                            attachment_completed += attachment_count
                        else:
                            self.stderr.write(
                                f"乐采附件正文未完整提取 {item.announcement_id}: "
                                f"{'；'.join(attachment_errors)}"
                            )
                    except LecaiDetailSessionUnavailable as exc:
                        detail_browser_enabled = False
                        self.stderr.write(f"{exc}；本轮停止访问乐采详情，继续尝试公告原文")
                    except lecai.LecaiChallengeRequired as exc:
                        detail_browser_enabled = False
                        self.stderr.write(f"乐采详情需要人工验证，后续改用公告原文：{exc}")
                    except Exception as exc:
                        self.stderr.write(f"乐采正文读取失败 {item.announcement_id}，改用公告原文：{exc}")

                if not content:
                    source_urls = extract_source_urls(
                        item.announcement_url,
                        detail.get("announcementUrl"),
                        detail.get("announcementUrls"),
                    )
                    source_result = None
                    for source_url in source_urls:
                        try:
                            source_result = source_fetcher.fetch_result(
                                source_url,
                                title=item.title,
                            )
                            source_completed += 1
                            break
                        except Exception as exc:
                            self.stderr.write(
                                f"公告原文直接读取失败 {item.announcement_id}，"
                                f"改用浏览器 {source_url}: {exc}"
                            )
                            if source_browser is None and source_browser_enabled:
                                try:
                                    source_browser = stack.enter_context(PublicSourceBrowser(
                                        float(options["timeout"] or 30),
                                        shared_browser=getattr(detail_browser, "browser", None),
                                    ))
                                except Exception as browser_exc:
                                    source_browser_enabled = False
                                    self.stderr.write(f"公告原文浏览器不可用：{browser_exc}")
                            if source_browser is not None and source_browser_enabled:
                                try:
                                    source_result = source_browser.fetch_result(
                                        source_url,
                                    )
                                    browser_source_completed += 1
                                    break
                                except Exception as browser_exc:
                                    self.stderr.write(
                                        f"公告原文浏览器读取失败 {item.announcement_id} "
                                        f"{source_url}: {browser_exc}"
                                    )

                    if source_result is not None:
                        content = source_result.content
                        attachment_detail = {
                            "fileUrlInfoList": [
                                {"urlName": attachment.name, "url": attachment.url}
                                for attachment in source_result.attachments
                            ],
                        }
                        content, attachments_complete, attachment_count, attachment_errors = append_attachment_text(
                            content,
                            attachment_detail,
                            attachment_fetcher,
                        )
                        content_complete = attachments_complete
                        if attachments_complete:
                            attachment_completed += attachment_count
                        else:
                            self.stderr.write(
                                f"公告原文附件未完整提取 {item.announcement_id}: "
                                f"{'；'.join(attachment_errors)}"
                            )

                if not (
                    content
                    and not lecai.has_unresolved_private_chars(content)
                    and not is_code_like_source_content(content)
                ):
                    content = ""
                    content_complete = False
                persistence_executor.submit(
                    _persist_content_result,
                    item,
                    raw_content=raw_content,
                    content=content,
                    content_complete=content_complete,
                    attempted_on=scheduled_date,
                ).result()
                if not content_complete:
                    failed += 1

                if index % 25 == 0 or index == selected_count:
                    self.stdout.write(
                        f"正文补全进度 {index}/{selected_count}，"
                        f"乐采详情 {lecai_completed}，公告原文 {source_completed}，"
                        f"浏览器原文 {browser_source_completed}，失败 {failed}"
                    )
                sleep_seconds = _random_sleep_seconds(sleep_min, sleep_max)
                if sleep_seconds:
                    time.sleep(sleep_seconds)

        completion_label = "公告正文补全本轮结束" if stopped_on_date_change else "公告正文补全完成"
        self.stdout.write(self.style.SUCCESS(
            f"{completion_label}：乐采详情 {lecai_completed} 条，附件正文 {attachment_completed} 个，"
            f"公告原文 {source_completed} 条，浏览器原文 {browser_source_completed} 条，"
            f"失败 {failed} 条。"
        ))
        if scheduled_date is not None:
            status = "more" if not stopped_on_date_change and selected_count == limit else "done"
            self.stdout.write(f"正文补全批次状态 {status}")
