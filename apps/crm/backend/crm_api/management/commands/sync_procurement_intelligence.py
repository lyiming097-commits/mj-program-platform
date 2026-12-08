from __future__ import annotations

from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from crm_api.procurement_credentials import ProcurementCredentialError
from crm_api.procurement_intelligence_sync import (
    ProcurementSyncError,
    sync_announcements_for_date,
)


class Command(BaseCommand):
    help = "从独立招采情报 App 的公开接口同步并按 CRM 规则筛选公告。"

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--date", dest="target_date", help="同步指定北京时间日期，格式 YYYY-MM-DD")
        group.add_argument(
            "--lookback-days",
            type=int,
            default=3,
            help="从昨天向前回拉的北京时间自然日数，包含昨天，默认 3 天",
        )
        parser.add_argument(
            "--between-date-sleep",
            type=float,
            default=2,
            help="连续请求多个日期时，每个整日请求之间等待的秒数，默认 2 秒",
        )

    def handle(self, *args, **options):
        target_date_text = str(options.get("target_date") or "").strip()
        if target_date_text:
            try:
                target_date = date.fromisoformat(target_date_text)
            except ValueError as exc:
                raise CommandError("同步日期格式错误，请使用 YYYY-MM-DD") from exc
            dates = [target_date]
        else:
            days = max(1, min(31, int(options.get("lookback_days") or 3)))
            end_date = timezone.localdate() - timedelta(days=1)
            dates = [end_date - timedelta(days=offset) for offset in range(days - 1, -1, -1)]

        sleep_seconds = max(0, min(60, float(options.get("between_date_sleep") or 0)))
        total = {
            "dates": 0,
            "received": 0,
            "alreadyProcessed": 0,
            "emptyContent": 0,
            "unmatched": 0,
            "excluded": 0,
            "noAssignee": 0,
            "saved": 0,
        }
        for index, target_date in enumerate(dates):
            if index and sleep_seconds:
                import time

                time.sleep(sleep_seconds)
            try:
                stats = sync_announcements_for_date(target_date)
            except (ProcurementSyncError, ProcurementCredentialError) as exc:
                raise CommandError(str(exc)) from exc
            total["dates"] += 1
            for key in total:
                if key != "dates":
                    total[key] += int(stats.get(key) or 0)
            self.stdout.write(
                f"{target_date.isoformat()}: received={stats['received']} "
                f"processed={stats['alreadyProcessed']} empty={stats['emptyContent']} "
                f"unmatched={stats['unmatched']} excluded={stats['excluded']} "
                f"no_assignee={stats['noAssignee']} saved={stats['saved']}"
            )

        self.stdout.write(self.style.SUCCESS(
            "同步完成："
            f"日期 {total['dates']}，拉取 {total['received']}，已处理 {total['alreadyProcessed']}，"
            f"无正文 {total['emptyContent']}，未命中 {total['unmatched']}，排除 {total['excluded']}，"
            f"无负责人 {total['noAssignee']}，入池 {total['saved']}"
        ))
