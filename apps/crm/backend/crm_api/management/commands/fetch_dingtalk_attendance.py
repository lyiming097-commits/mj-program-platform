import json
import time
from datetime import date, datetime, timedelta

import requests
from django.core.management.base import BaseCommand, CommandError

from crm_api.dingtalk.client import _get_app_access_token
from crm_api.models import Employee


ATTENDANCE_LIST_URL = "https://oapi.dingtalk.com/attendance/list"
ATTENDANCE_LIST_RECORD_URL = "https://oapi.dingtalk.com/attendance/listRecord"


def _chunks(items, size):
    for index in range(0, len(items), size):
        yield items[index:index + size]


def _format_day_range(day_value: str) -> tuple[str, str]:
    try:
        parsed = datetime.strptime(day_value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError("--date must use YYYY-MM-DD") from exc
    return (
        f"{parsed.isoformat()} 00:00:00",
        f"{parsed.isoformat()} 23:59:59",
    )


def _parse_day(day_value: str, option_name: str) -> date:
    try:
        return datetime.strptime(day_value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise CommandError(f"{option_name} must use YYYY-MM-DD") from exc


def _iter_days(start_day: date, end_day: date):
    current = start_day
    while current <= end_day:
        yield current
        current += timedelta(days=1)


def _request_dingtalk(url: str, token: str, payload: dict) -> dict:
    response = requests.post(f"{url}?access_token={token}", json=payload, timeout=30)
    try:
        data = response.json()
    except ValueError as exc:
        raise CommandError(f"DingTalk returned non-JSON response: {response.text[:500]}") from exc
    if response.status_code >= 400:
        raise CommandError(f"DingTalk HTTP {response.status_code}: {json.dumps(data, ensure_ascii=False)}")
    if data.get("errcode") not in (0, "0"):
        raise CommandError(f"DingTalk error: {json.dumps(data, ensure_ascii=False)}")
    return data


class Command(BaseCommand):
    help = "Fetch DingTalk attendance records and print response shape/sample. Does not write database."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            default=date.today().isoformat(),
            help="Attendance date, YYYY-MM-DD. Default: today.",
        )
        parser.add_argument(
            "--start-date",
            default="",
            help="Start attendance date, YYYY-MM-DD. When set with --end-date, fetch a date range.",
        )
        parser.add_argument(
            "--end-date",
            default="",
            help="End attendance date, YYYY-MM-DD. When set with --start-date, fetch a date range.",
        )
        parser.add_argument(
            "--detail",
            action="store_true",
            help="Use attendance/listRecord for raw clock-in detail instead of attendance/list result.",
        )
        parser.add_argument(
            "--limit-users",
            type=int,
            default=0,
            help="Limit active users for probing. Default: all active users.",
        )
        parser.add_argument(
            "--sample-size",
            type=int,
            default=5,
            help="Number of sample records to print.",
        )
        parser.add_argument(
            "--progress-every",
            type=int,
            default=10,
            help="Print progress every N days during range fetch. Default: 10.",
        )

    def handle(self, *args, **options):
        user_ids = [
            str(user_id or "").strip()
            for user_id in Employee.objects.filter(status=Employee.STATUS_ACTIVE)
            .order_by("user_id")
            .values_list("user_id", flat=True)
            if str(user_id or "").strip()
        ]
        if options["limit_users"] and options["limit_users"] > 0:
            user_ids = user_ids[:options["limit_users"]]
        if not user_ids:
            raise CommandError("No active organization employees found.")

        token = _get_app_access_token()
        range_start = str(options.get("start_date") or "").strip()
        range_end = str(options.get("end_date") or "").strip()
        if range_start or range_end:
            if not range_start or not range_end:
                raise CommandError("--start-date and --end-date must be used together")
            start_day = _parse_day(range_start, "--start-date")
            end_day = _parse_day(range_end, "--end-date")
            if end_day < start_day:
                raise CommandError("--end-date cannot be earlier than --start-date")
            return self._handle_range(options, token, user_ids, start_day, end_day)

        start_at, end_at = _format_day_range(options["date"])
        records = []
        request_count = 0
        if options["detail"]:
            for batch_user_ids in _chunks(user_ids, 50):
                request_count += 1
                data = _request_dingtalk(
                    ATTENDANCE_LIST_RECORD_URL,
                    token,
                    {
                        "checkDateFrom": start_at,
                        "checkDateTo": end_at,
                        "userIds": batch_user_ids,
                    },
                )
                records.extend(data.get("recordresult") or [])
            endpoint = "attendance/listRecord"
        else:
            for batch_user_ids in _chunks(user_ids, 50):
                offset = 0
                while True:
                    request_count += 1
                    data = _request_dingtalk(
                        ATTENDANCE_LIST_URL,
                        token,
                        {
                            "workDateFrom": start_at,
                            "workDateTo": end_at,
                            "userIdList": batch_user_ids,
                            "offset": offset,
                            "limit": 50,
                            "isI18n": False,
                        },
                    )
                    records.extend(data.get("recordresult") or [])
                    if not data.get("hasMore"):
                        break
                    offset += 50
            endpoint = "attendance/list"

        field_names = sorted({key for record in records if isinstance(record, dict) for key in record.keys()})
        summary = {
            "endpoint": endpoint,
            "date": options["date"],
            "activeUserCount": len(user_ids),
            "requestCount": request_count,
            "recordCount": len(records),
            "fields": field_names,
            "samples": records[:max(0, int(options["sample_size"] or 0))],
        }
        self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2, default=str))

    def _handle_range(self, options, token: str, user_ids: list[str], start_day: date, end_day: date):
        started_at = time.monotonic()
        detail = bool(options["detail"])
        total_records = 0
        total_requests = 0
        daily_counts = []
        field_names = set()
        samples = []
        sample_size = max(0, int(options["sample_size"] or 0))
        progress_every = max(0, int(options["progress_every"] or 0))
        days = list(_iter_days(start_day, end_day))

        for day_index, current_day in enumerate(days, start=1):
            start_at, end_at = _format_day_range(current_day.isoformat())
            day_records = []
            day_requests = 0
            if detail:
                for batch_user_ids in _chunks(user_ids, 50):
                    day_requests += 1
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
            else:
                for batch_user_ids in _chunks(user_ids, 50):
                    offset = 0
                    while True:
                        day_requests += 1
                        data = _request_dingtalk(
                            ATTENDANCE_LIST_URL,
                            token,
                            {
                                "workDateFrom": start_at,
                                "workDateTo": end_at,
                                "userIdList": batch_user_ids,
                                "offset": offset,
                                "limit": 50,
                                "isI18n": False,
                            },
                        )
                        day_records.extend(data.get("recordresult") or [])
                        if not data.get("hasMore"):
                            break
                        offset += 50

            total_records += len(day_records)
            total_requests += day_requests
            daily_counts.append({
                "date": current_day.isoformat(),
                "requestCount": day_requests,
                "recordCount": len(day_records),
            })
            field_names.update(
                key
                for record in day_records
                if isinstance(record, dict)
                for key in record.keys()
            )
            if len(samples) < sample_size:
                samples.extend(day_records[:sample_size - len(samples)])

            if progress_every and (day_index % progress_every == 0 or day_index == len(days)):
                elapsed = time.monotonic() - started_at
                self.stderr.write(
                    f"progress {day_index}/{len(days)} days, "
                    f"requests={total_requests}, records={total_records}, elapsed={elapsed:.2f}s"
                )

        elapsed = time.monotonic() - started_at
        endpoint = "attendance/listRecord" if detail else "attendance/list"
        non_empty_days = [item for item in daily_counts if item["recordCount"]]
        summary = {
            "endpoint": endpoint,
            "startDate": start_day.isoformat(),
            "endDate": end_day.isoformat(),
            "dayCount": len(days),
            "activeUserCount": len(user_ids),
            "requestCount": total_requests,
            "recordCount": total_records,
            "nonEmptyDayCount": len(non_empty_days),
            "elapsedSeconds": round(elapsed, 3),
            "averageSecondsPerDay": round(elapsed / len(days), 3) if days else 0,
            "averageRecordsPerDay": round(total_records / len(days), 2) if days else 0,
            "fields": sorted(field_names),
            "dailyCounts": daily_counts,
            "samples": samples,
        }
        self.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
