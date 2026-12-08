from __future__ import annotations

import hashlib
import os
import re
import time
from contextlib import ExitStack
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from procurement_intelligence_api import lecai
from procurement_intelligence_api.attachment_text import AttachmentTextFetcher, append_attachment_text
from procurement_intelligence_api.content_fetch import PublicSourceFetcher, is_code_like_source_content
from procurement_intelligence_api.models import ProcurementAnnouncement


ALLOWED_FIRST_TYPES = {"采购预告", "采购公告", "采购结果"}
URL_PATTERN = re.compile(r"https?://")
UPDATE_FIELDS = [
    "source",
    "subscription_name",
    "title",
    "project_code",
    "project_name",
    "purchaser_org_name",
    "bid_supplier_org_name",
    "purchase_way_name",
    "first_ann_type_name",
    "second_ann_type_name",
    "province_name",
    "city_name",
    "announcement_url",
    "released_time",
    "apply_expire_time",
    "tender_expire_time",
    "budget_amount",
    "bid_amount",
    "content",
    "source_content_raw",
    "content_is_full",
    "content_fetched_at",
    "source_imported_at",
    "updated_at",
]


def _text(row: dict, key: str) -> str:
    return str(row.get(key) or "").strip()


def _model_text(row: dict, key: str, field_name: str) -> str:
    value = _text(row, key)
    max_length = ProcurementAnnouncement._meta.get_field(field_name).max_length
    return value[:max_length] if max_length else value


def _first_url(value: str) -> str:
    text = str(value or "").strip()
    match = URL_PATTERN.search(text)
    if not match:
        return ""
    next_match = URL_PATTERN.search(text, match.end())
    candidate = text[match.start():next_match.start() if next_match else len(text)].strip().rstrip(",，")
    if "{" not in candidate and "," in candidate:
        candidate = candidate.split(",", 1)[0].strip()
    return candidate.strip().strip("\"'")


def _datetime_or_none(value: str):
    normalized = str(value or "").strip()
    if not normalized:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(normalized, fmt)
            return timezone.make_aware(parsed, timezone.get_current_timezone())
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed.astimezone(timezone.get_current_timezone())


def _target_released_date(value: str | None) -> date | None:
    normalized = str(value or "").strip()
    if not normalized:
        return None
    return date.fromisoformat(normalized)


def _released_date_decision(value, target: date | None) -> tuple[bool, bool]:
    if target is None:
        return True, False
    if value is None:
        return False, False
    released_date = timezone.localdate(value)
    return released_date == target, released_date < target


def _money_in_yuan(value: str):
    normalized = str(value or "").replace(",", "").strip()
    if not normalized:
        return None
    try:
        return Decimal(normalized) / Decimal("100")
    except (InvalidOperation, ValueError):
        return None


def _announcement_id(row: dict) -> str:
    explicit = _text(row, "announcementId")
    if explicit:
        normalized = re.sub(r"^(?:BID){2,}", "BID", explicit)
        if len(normalized) <= ProcurementAnnouncement._meta.get_field("announcement_id").max_length:
            return normalized
        return f"lecai_{hashlib.sha256(explicit.encode('utf-8')).hexdigest()}"
    seed = "|".join([
        _text(row, "announcementTitle"),
        _text(row, "projectCode"),
        _text(row, "releasedTime"),
        _text(row, "announcementUrl"),
    ])
    return f"lecai_{hashlib.sha1(seed.encode('utf-8')).hexdigest()}" if seed.strip("|") else ""


def _subscription_items_with_auth_retry(client, credentials, payload: dict) -> tuple[dict, bool]:
    try:
        return client.subscription_items(payload), False
    except Exception as exc:
        if not lecai.is_auth_expired_error(exc):
            raise
        client.login(credentials)
        return client.subscription_items(payload), True


def _build_item(row: dict, imported_at) -> ProcurementAnnouncement | None:
    first_type = _text(row, "firstAnnTypeName")
    announcement_id = _announcement_id(row)
    if first_type not in ALLOWED_FIRST_TYPES or not announcement_id:
        return None
    province = _text(row, "provinceFlagName") or _text(row, "districtProvinceName")
    city = _text(row, "cityFlagName") or _text(row, "districtCityName")
    if province in {"北京", "上海", "天津", "重庆"}:
        province, city = f"{province}市", ""
    source_content = _text(row, "content") or _text(row, "annContentHighLight")
    content_is_full = bool(
        row.get("_content_is_full")
        and source_content
        and not lecai.has_unresolved_private_chars(source_content)
        and not is_code_like_source_content(source_content)
    )
    return ProcurementAnnouncement(
        announcement_id=announcement_id,
        source="乐采",
        subscription_name=_model_text(row, "subscription_name", "subscription_name"),
        title=_text(row, "announcementTitle") or _text(row, "annTitleHighLight"),
        project_code=_model_text(row, "projectCode", "project_code"),
        project_name=_text(row, "projectName"),
        purchaser_org_name=_text(row, "purchaserOrgName") or _text(row, "purchaserOrgNameKey"),
        bid_supplier_org_name=_text(row, "bidSupplierOrgName"),
        purchase_way_name=_model_text(row, "purchaseWayName", "purchase_way_name"),
        first_ann_type_name=first_type,
        second_ann_type_name=_model_text(row, "secondAnnTypeName", "second_ann_type_name"),
        province_name=province[:ProcurementAnnouncement._meta.get_field("province_name").max_length],
        city_name=city[:ProcurementAnnouncement._meta.get_field("city_name").max_length],
        announcement_url=_first_url(_text(row, "announcementUrl")),
        released_time=_datetime_or_none(_text(row, "releasedTime")),
        apply_expire_time=_datetime_or_none(_text(row, "applyExpireTime")),
        tender_expire_time=_datetime_or_none(_text(row, "tenderExpireTime")),
        budget_amount=_money_in_yuan(_text(row, "budgetAmount")),
        bid_amount=_money_in_yuan(_text(row, "bidAmount")),
        content=source_content if content_is_full else "",
        source_content_raw=_text(row, "_source_content_raw"),
        content_is_full=content_is_full,
        content_fetched_at=imported_at if content_is_full else None,
        source_imported_at=imported_at,
        updated_at=imported_at,
    )


def _restore_existing_content(
    item: ProcurementAnnouncement,
    preserved: tuple[str, object, str, bool] | None,
) -> bool:
    if preserved is None:
        return False
    content, fetched_at, source_content_raw, content_is_full = preserved
    item.content = content
    item.content_fetched_at = fetched_at
    item.source_content_raw = source_content_raw or item.source_content_raw
    item.content_is_full = content_is_full
    return content_is_full


class Command(BaseCommand):
    help = "Synchronize procurement announcements from the configured Lecai subscriptions."

    def add_arguments(self, parser):
        parser.add_argument("--page-size", type=int, default=100)
        parser.add_argument("--max-pages", type=int, default=1, help="每个订阅最多同步页数，0 表示全部")
        parser.add_argument("--released-time-range", default=None)
        parser.add_argument(
            "--released-date",
            default=None,
            help="只写入指定北京时间日期发布的公告，格式 YYYY-MM-DD",
        )
        parser.add_argument("--sleep", type=float, default=0.5)
        parser.add_argument("--timeout", type=float, default=30)
        parser.add_argument("--base-url", default=lecai.BASE_URL)
        parser.add_argument("--subscription-id", action="append")
        parser.add_argument("--detail-sleep", type=float, default=0.25)
        parser.add_argument(
            "--skip-content-details",
            action="store_true",
            help="只同步列表字段，不通过详情接口补全正文",
        )

    def handle(self, *args, **options):
        try:
            target_released_date = _target_released_date(options.get("released_date"))
        except ValueError as exc:
            raise CommandError("发布日期格式错误，请使用 YYYY-MM-DD") from exc

        credential_path = os.getenv("LECAI_CREDENTIALS_FILE", "").strip()
        try:
            credentials = lecai.read_credentials(Path(credential_path) if credential_path else None)
            client = lecai.LecaiClient(options["base_url"], float(options["timeout"] or 30))
            client.login(credentials)
        except Exception as exc:
            raise CommandError(f"乐采登录失败：{exc}") from exc

        subscriptions = client.subscriptions()
        wanted_ids = {str(value) for value in (options.get("subscription_id") or [])}
        if wanted_ids:
            subscriptions = [item for item in subscriptions if str(item.get("id")) in wanted_ids]
        if not subscriptions:
            raise CommandError("没有可同步的乐采订阅")

        page_size = max(1, min(300, int(options["page_size"] or 100)))
        max_pages = max(0, int(options["max_pages"] or 0))
        sleep_seconds = max(0, float(options["sleep"] or 0))
        imported_at = timezone.now()
        seen = set()
        scanned = 0
        skipped = 0
        items = []
        source_rows = {}

        for subscription in subscriptions:
            subscription_id = str(subscription.get("id") or "")
            detail = client.subscription_detail(subscription_id)
            total_pages = 1
            page = 1
            while page <= total_pages:
                page_has_older_items = False
                payload = lecai.build_page_payload(
                    subscription,
                    detail,
                    page,
                    page_size,
                    options.get("released_time_range"),
                )
                page_data, did_relogin = _subscription_items_with_auth_retry(
                    client,
                    credentials,
                    payload,
                )
                if did_relogin:
                    self.stderr.write(f"乐采会话失效，重新登录后继续列表第 {page} 页")
                page_items = page_data.get("data") or []
                total_pages = max(1, lecai.to_int(page_data.get("totalPages"), 1))
                for raw_item in page_items:
                    scanned += 1
                    item = _build_item(lecai.flatten_item(raw_item, subscription), imported_at)
                    if item is None:
                        skipped += 1
                        continue
                    include_item, is_older = _released_date_decision(
                        item.released_time,
                        target_released_date,
                    )
                    page_has_older_items = page_has_older_items or is_older
                    if not include_item or item.announcement_id in seen:
                        skipped += 1
                        continue
                    seen.add(item.announcement_id)
                    items.append(item)
                    source_rows[item.announcement_id] = raw_item
                if target_released_date is not None and page_has_older_items:
                    break
                if max_pages and page >= max_pages:
                    break
                page += 1
                if sleep_seconds:
                    time.sleep(sleep_seconds)
            self.stdout.write(f"同步订阅：{subscription.get('name') or subscription_id}")

        if target_released_date is not None:
            self.stdout.write(f"目标发布日期（北京时间）：{target_released_date.isoformat()}")

        if not items:
            self.stdout.write(f"没有新数据，扫描 {scanned} 条，跳过 {skipped} 条")
            return

        existing_content = {
            announcement_id: (content, fetched_at, source_content_raw, content_is_full)
            for announcement_id, content, fetched_at, source_content_raw, content_is_full in ProcurementAnnouncement.objects.filter(
                announcement_id__in=[item.announcement_id for item in items],
            ).exclude(content="").values_list(
                "announcement_id",
                "content",
                "content_fetched_at",
                "source_content_raw",
                "content_is_full",
            )
        }
        pending_details = []
        for item in items:
            if _restore_existing_content(item, existing_content.get(item.announcement_id)):
                continue
            pending_details.append(item)

        detail_completed = 0
        attachment_completed = 0
        source_completed = 0
        detail_failed = 0
        if pending_details and not options["skip_content_details"]:
            detail_sleep = max(0, float(options["detail_sleep"] or 0))
            detail_browser = None
            detail_browser_enabled = True
            source_fetcher = PublicSourceFetcher(float(options["timeout"] or 30))
            attachment_fetcher = AttachmentTextFetcher(float(options["timeout"] or 30))
            with ExitStack() as stack:
                try:
                    detail_browser = stack.enter_context(lecai.LecaiDetailBrowser(
                        credentials,
                        options["base_url"],
                        float(options["timeout"] or 30),
                    ))
                except Exception as exc:
                    detail_browser_enabled = False
                    self.stderr.write(f"乐采详情浏览器不可用，改用公告原文：{exc}")

                for item in pending_details:
                    raw_item = source_rows.get(item.announcement_id) or {}
                    content = ""
                    content_complete = False
                    if detail_browser is not None and detail_browser_enabled:
                        try:
                            detail = detail_browser.announcement_detail(
                                item.announcement_id,
                                raw_item.get("bidSource"),
                            )
                            raw_content = lecai.extract_raw_content(detail)
                            if raw_content:
                                item.source_content_raw = raw_content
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
                                detail_completed += 1
                                attachment_completed += attachment_count
                            else:
                                self.stderr.write(
                                    f"乐采附件正文未完整提取 {item.announcement_id}: "
                                    f"{'；'.join(attachment_errors)}"
                                )
                        except lecai.LecaiChallengeRequired as exc:
                            detail_browser_enabled = False
                            self.stderr.write(f"乐采详情需要人工验证，后续改用公告原文：{exc}")
                        except Exception as exc:
                            self.stderr.write(
                                f"乐采正文读取失败 {item.announcement_id}，改用公告原文：{exc}"
                            )

                    if not content and item.announcement_url:
                        try:
                            content = source_fetcher.fetch(item.announcement_url)
                            content_complete = True
                            source_completed += 1
                        except Exception as exc:
                            self.stderr.write(f"公告原文读取失败 {item.announcement_id}: {exc}")

                    if content and not lecai.has_unresolved_private_chars(content):
                        item.content = content
                        item.content_is_full = content_complete
                        item.content_fetched_at = imported_at if content_complete else None
                        if not content_complete:
                            detail_failed += 1
                    else:
                        detail_failed += 1
                    if detail_sleep:
                        time.sleep(detail_sleep)

        with transaction.atomic():
            ProcurementAnnouncement.objects.bulk_create(
                items,
                batch_size=500,
                update_conflicts=True,
                update_fields=UPDATE_FIELDS,
                unique_fields=["announcement_id"],
            )
        self.stdout.write(self.style.SUCCESS(
            f"乐采同步完成：写入 {len(items)} 条，扫描 {scanned} 条，跳过 {skipped} 条，"
            f"乐采详情正文 {detail_completed} 条，附件正文 {attachment_completed} 个，"
            f"公告原文 {source_completed} 条，"
            f"正文失败 {detail_failed} 条，"
            f"数据库共 {ProcurementAnnouncement.objects.count()} 条。"
        ))
