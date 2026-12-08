from __future__ import annotations

from datetime import datetime, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from crm_api.models import Employee


def _parse_day(value: str, option_name: str):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError(f"{option_name} must use YYYY-MM-DD") from exc


def _iter_days(start_day, end_day):
    current = start_day
    while current <= end_day:
        yield current
        current += timedelta(days=1)


class Command(BaseCommand):
    help = "Recalculate CRM attendance abnormal records into local abnormal table."

    def add_arguments(self, parser):
        parser.add_argument("--start-date", default="", help="Start date, YYYY-MM-DD.")
        parser.add_argument("--end-date", default="", help="End date, YYYY-MM-DD.")
        parser.add_argument("--days", type=int, default=92, help="Days back from today when date range is omitted.")
        parser.add_argument(
            "--user-id",
            action="append",
            default=[],
            help="Limit refresh to one DingTalk user ID. Can be passed multiple times.",
        )

    def handle(self, *args, **options):
        today = timezone.localdate()
        start_option = str(options.get("start_date") or "").strip()
        end_option = str(options.get("end_date") or "").strip()
        if start_option or end_option:
            if not start_option or not end_option:
                raise CommandError("--start-date and --end-date must be used together")
            start_day = _parse_day(start_option, "--start-date")
            end_day = _parse_day(end_option, "--end-date")
        else:
            days = max(0, int(options.get("days") or 0))
            end_day = today
            start_day = today - timedelta(days=days)
        if end_day < start_day:
            raise CommandError("--end-date cannot be earlier than --start-date")

        requested_user_ids = [
            str(user_id or "").strip()
            for user_id in options.get("user_id", [])
            if str(user_id or "").strip()
        ]
        user_query = Employee.objects.filter(status=Employee.STATUS_ACTIVE)
        if requested_user_ids:
            user_query = user_query.filter(user_id__in=requested_user_ids)
        user_ids = [
            str(user_id or "").strip()
            for user_id in user_query.order_by("user_id").values_list("user_id", flat=True)
            if str(user_id or "").strip()
        ]
        if not user_ids:
            raise CommandError("No matching active organization employees found.")

        from crm_api.crm.views import sync_crm_attendance_abnormal_records
        days = list(_iter_days(start_day, end_day))
        result = sync_crm_attendance_abnormal_records(
            user_ids,
            days,
            actor_user_id="refresh_crm_attendance_abnormal",
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Refreshed CRM attendance abnormal records: range={start_day}..{end_day}, "
                f"users={result['users']}, dates={result['dates']}, "
                f"created={result['created']}, updated={result['updated']}, skipped={result['skipped']}"
            )
        )
