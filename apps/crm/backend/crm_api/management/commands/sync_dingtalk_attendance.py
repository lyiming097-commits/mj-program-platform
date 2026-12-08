from __future__ import annotations

from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from crm_api.dingtalk.client import _get_app_access_token
from crm_api.management.commands.fetch_dingtalk_attendance import (
    ATTENDANCE_LIST_RECORD_URL,
    _chunks,
    _request_dingtalk,
)
from crm_api.models import DingTalkAttendanceRecord, Employee

VALID_CHECK_TYPES = {
    DingTalkAttendanceRecord.CHECK_TYPE_ON_DUTY,
    DingTalkAttendanceRecord.CHECK_TYPE_OFF_DUTY,
}
VALID_TIME_RESULTS = {"Normal", "Late", "Early"}
def _parse_day(value: str, option_name: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError(f"{option_name} must use YYYY-MM-DD") from exc


def _iter_days(start_day: date, end_day: date):
    current = start_day
    while current <= end_day:
        yield current
        current += timedelta(days=1)


def _to_datetime(value):
    if value in (None, "", 0, "0"):
        return None
    try:
        milliseconds = int(value)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.get_current_timezone())


def _to_decimal(value):
    normalized = str(value or "").strip()
    if not normalized:
        return None
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _record_date_from_payload(payload: dict, fallback_day: date) -> date:
    work_date = _to_datetime(payload.get("workDate"))
    return (work_date.date() if work_date else fallback_day)


def _attendance_type_from_payload(payload: dict) -> str:
    return (
        DingTalkAttendanceRecord.ATTENDANCE_TYPE_OUTSIDE
        if str(payload.get("locationResult") or "").strip() == "Outside"
        else DingTalkAttendanceRecord.ATTENDANCE_TYPE_OFFICE
    )


def _build_record(payload: dict, fallback_day: date, known_user_ids: set[str]) -> DingTalkAttendanceRecord | None:
    record_id_value = str(payload.get("id") or "").strip()
    user_id = str(payload.get("userId") or "").strip()
    if not record_id_value or not user_id:
        return None
    if user_id not in known_user_ids:
        return None
    try:
        record_id = int(record_id_value)
    except (TypeError, ValueError):
        return None
    check_type = str(payload.get("checkType") or "")
    time_result = str(payload.get("timeResult") or "")
    if check_type not in VALID_CHECK_TYPES or time_result not in VALID_TIME_RESULTS:
        return None
    return DingTalkAttendanceRecord(
        record_id=record_id,
        user_id=user_id,
        record_date=_record_date_from_payload(payload, fallback_day),
        planned_check_time=_to_datetime(payload.get("baseCheckTime") or payload.get("planCheckTime")),
        actual_check_time=_to_datetime(payload.get("userCheckTime")),
        check_type=check_type,
        label=time_result,
        attendance_type=_attendance_type_from_payload(payload),
        outside_photo_url=str(payload.get("photoUrl") or "").strip(),
        outside_remark=str(payload.get("outsideRemark") or "").strip(),
        outside_address=str(payload.get("userAddress") or "").strip(),
        outside_longitude=_to_decimal(payload.get("userLongitude")),
        outside_latitude=_to_decimal(payload.get("userLatitude")),
        plan_id=payload.get("planId") or None,
        class_id=payload.get("classId") or None,
        group_id=payload.get("groupId") or None,
        source_type=str(payload.get("sourceType") or "").strip(),
        location_method=str(payload.get("locationMethod") or "").strip(),
        approve_id=str(payload.get("approveId") or "").strip(),
        approve_tag_name=str(payload.get("approveTagName") or "").strip(),
        proc_inst_id=str(payload.get("procInstId") or "").strip(),
        is_legal=str(payload.get("isLegal") or "").strip(),
        raw_payload=payload,
    )


class Command(BaseCommand):
    help = "Sync DingTalk attendance listRecord data into local database, replacing each synced day."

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
            "--progress-every",
            type=int,
            default=10,
            help="Print progress every N days. Default: 10.",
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
        progress_every = max(0, int(options.get("progress_every") or 0))
        all_days = list(_iter_days(start_day, end_day))
        total_requests = 0
        total_records = 0
        total_inserted = 0
        total_deleted = 0

        for day_index, current_day in enumerate(all_days, start=1):
            start_at = datetime.combine(current_day, dt_time.min).strftime("%Y-%m-%d %H:%M:%S")
            end_at = datetime.combine(current_day, dt_time.max.replace(microsecond=0)).strftime("%Y-%m-%d %H:%M:%S")
            day_records = []
            for batch_user_ids in _chunks(user_ids, 50):
                total_requests += 1
                data = _request_dingtalk(
                    ATTENDANCE_LIST_RECORD_URL,
                    token,
                    {
                        "checkDateFrom": start_at,
                        "checkDateTo": end_at,
                        "userIds": batch_user_ids,
                    },
                )
                day_records.extend(data.get("recordresult") or [])

            model_rows = []
            seen_record_ids = set()
            for record in day_records:
                model = _build_record(record, current_day, known_user_ids)
                if model is None or model.record_id in seen_record_ids:
                    continue
                seen_record_ids.add(model.record_id)
                model_rows.append(model)

            with transaction.atomic():
                delete_query = DingTalkAttendanceRecord.objects.filter(record_date=current_day)
                if requested_user_ids:
                    delete_query = delete_query.filter(user_id__in=user_ids)
                deleted, _ = delete_query.delete()
                total_deleted += deleted
                if seen_record_ids:
                    duplicate_deleted, _ = DingTalkAttendanceRecord.objects.filter(record_id__in=seen_record_ids).delete()
                    total_deleted += duplicate_deleted
                if model_rows:
                    DingTalkAttendanceRecord.objects.bulk_create(
                        model_rows,
                        batch_size=500,
                    )

            total_records += len(day_records)
            total_inserted += len(model_rows)
            if progress_every and (day_index % progress_every == 0 or day_index == len(all_days)):
                self.stdout.write(
                    f"progress {day_index}/{len(all_days)} days, "
                    f"requests={total_requests}, fetched={total_records}, inserted={total_inserted}, deleted={total_deleted}"
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Synced DingTalk attendance: range={start_day}..{end_day}, "
                f"users={len(user_ids)}, requests={total_requests}, fetched={total_records}, "
                f"inserted={total_inserted}, deleted={total_deleted}"
            )
        )
        from crm_api.crm.views import sync_crm_attendance_abnormal_records
        abnormal_result = sync_crm_attendance_abnormal_records(
            user_ids,
            all_days,
            actor_user_id="sync_dingtalk_attendance",
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Updated CRM attendance abnormal records: "
                f"users={abnormal_result['users']}, dates={abnormal_result['dates']}, "
                f"created={abnormal_result['created']}, updated={abnormal_result['updated']}, "
                f"skipped={abnormal_result['skipped']}"
            )
        )
