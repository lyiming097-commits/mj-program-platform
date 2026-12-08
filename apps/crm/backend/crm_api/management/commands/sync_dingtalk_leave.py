from __future__ import annotations

from datetime import date, datetime, time as dt_time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api.dingtalk.client import _get_app_access_token
from crm_api.management.commands.fetch_dingtalk_attendance import _chunks, _request_dingtalk
from crm_api.models import DingTalkLeaveRecord, Employee


DINGTALK_LEAVE_STATUS_URL = "https://oapi.dingtalk.com/topapi/attendance/getleavestatus"


def _parse_day(value: str, option_name: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError(f"{option_name} must use YYYY-MM-DD") from exc


def _timestamp_ms_for_day(day: date, *, end: bool = False) -> int:
    clock = dt_time.max.replace(microsecond=0) if end else dt_time.min
    value = datetime.combine(day, clock)
    aware = timezone.make_aware(value, timezone.get_current_timezone()) if timezone.is_naive(value) else value
    return int(aware.timestamp() * 1000)


def _to_datetime(value):
    if value in (None, "", 0, "0"):
        return None
    try:
        milliseconds = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.get_current_timezone())


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _iter_days(start_day: date, end_day: date):
    current_day = start_day
    while current_day <= end_day:
        yield current_day
        current_day += timedelta(days=1)


def _build_record(payload: dict, known_user_ids: set[str]) -> DingTalkLeaveRecord | None:
    user_id = str(payload.get("userid") or payload.get("userId") or "").strip()
    if not user_id or user_id not in known_user_ids:
        return None
    start_time = _to_datetime(payload.get("start_time") or payload.get("startTime"))
    end_time = _to_datetime(payload.get("end_time") or payload.get("endTime"))
    if start_time is None or end_time is None:
        return None
    return DingTalkLeaveRecord(
        user_id=user_id,
        start_time=start_time,
        end_time=end_time,
        leave_code=str(payload.get("leave_code") or payload.get("leaveCode") or "").strip(),
        duration_percent=_to_int(payload.get("duration_percent") or payload.get("durationPercent")),
        duration_unit=str(payload.get("duration_unit") or payload.get("durationUnit") or "").strip(),
        raw_payload=payload,
    )


class Command(BaseCommand):
    help = "Sync DingTalk leave status data into local database, replacing records overlapping the synced range."

    def add_arguments(self, parser):
        parser.add_argument(
            "--start-date",
            default="",
            help="Start date, YYYY-MM-DD. Default: 3 months ago.",
        )
        parser.add_argument(
            "--end-date",
            default="",
            help="End date, YYYY-MM-DD. Default: today.",
        )
        parser.add_argument(
            "--days",
            type=int,
            default=92,
            help="Number of days back from today when explicit date range is not provided. Default: 92.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=10,
            help="User count per DingTalk request. Default: 10.",
        )
        parser.add_argument(
            "--page-size",
            type=int,
            default=20,
            help="DingTalk page size. Default: 20.",
        )
        parser.add_argument(
            "--user-id",
            action="append",
            default=[],
            help="Limit sync to one DingTalk user ID. Can be passed multiple times.",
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
            for user_id in user_query
            .order_by("user_id")
            .values_list("user_id", flat=True)
            if str(user_id or "").strip()
        ]
        if not user_ids:
            raise CommandError("No matching active organization employees found.")

        token = _get_app_access_token()
        known_user_ids = set(user_ids)
        start_ms = _timestamp_ms_for_day(start_day)
        end_ms = _timestamp_ms_for_day(end_day, end=True)
        batch_size = max(1, min(100, int(options.get("batch_size") or 10)))
        page_size = max(1, min(20, int(options.get("page_size") or 20)))
        fetched_rows = []
        request_count = 0

        for batch_user_ids in _chunks(user_ids, batch_size):
            offset = 0
            while True:
                request_count += 1
                data = _request_dingtalk(
                    DINGTALK_LEAVE_STATUS_URL,
                    token,
                    {
                        "userid_list": ",".join(batch_user_ids),
                        "start_time": start_ms,
                        "end_time": end_ms,
                        "offset": offset,
                        "size": page_size,
                    },
                )
                result = data.get("result") if isinstance(data.get("result"), dict) else {}
                rows = result.get("leave_status") or []
                fetched_rows.extend(rows)
                if not result.get("has_more"):
                    break
                offset += page_size

        model_rows = []
        for row in fetched_rows:
            if not isinstance(row, dict):
                continue
            model = _build_record(row, known_user_ids)
            if model is not None:
                model_rows.append(model)

        start_dt = datetime.fromtimestamp(start_ms / 1000, tz=timezone.get_current_timezone())
        end_dt = datetime.fromtimestamp(end_ms / 1000, tz=timezone.get_current_timezone())
        from crm_api.crm.views import sync_crm_attendance_abnormal_records

        all_days = list(_iter_days(start_day, end_day))
        with transaction.atomic():
            delete_query = DingTalkLeaveRecord.objects.filter(
                start_time__lte=end_dt,
                end_time__gte=start_dt,
            )
            if requested_user_ids:
                delete_query = delete_query.filter(user_id__in=user_ids)
            deleted, _ = delete_query.delete()
            DingTalkLeaveRecord.objects.bulk_create(model_rows, batch_size=500)
            abnormal_result = sync_crm_attendance_abnormal_records(
                user_ids,
                all_days,
                actor_user_id="sync_dingtalk_leave",
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Synced DingTalk leave: range={start_day}..{end_day}, users={len(user_ids)}, "
                f"requests={request_count}, fetched={len(fetched_rows)}, inserted={len(model_rows)}, deleted={deleted}"
            )
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Updated CRM attendance abnormal records: "
                f"users={abnormal_result['users']}, dates={abnormal_result['dates']}, "
                f"created={abnormal_result['created']}, updated={abnormal_result['updated']}, "
                f"skipped={abnormal_result['skipped']}"
            )
        )
