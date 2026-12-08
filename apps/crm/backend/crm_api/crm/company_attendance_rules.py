"""Company calendar applied from the effective date set by a CRM administrator."""
from datetime import date, timedelta
import re

from django.db import transaction
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmBusinessSettingVersion, DingTalkAttendanceRecord, DingTalkLeaveRecord
from .business_settings import business_setting_response


KEY = "attendance-rules"
DEFAULT = {"start": "", "end": "", "effectiveDate": "", "workdays": [], "overrides": []}
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
# Dates and make-up workdays from the annual notices linked in the settings page.
NOTICES = {
    2025: ("202411/content_6986383.htm", [("01-01", "01-01"), ("01-28", "02-04"), ("04-04", "04-06"), ("05-01", "05-05"), ("05-31", "06-02"), ("10-01", "10-08")],
           ["01-26", "02-08", "04-27", "09-28", "10-11"]),
    2026: ("202511/content_7047091.htm", [("01-01", "01-03"), ("02-15", "02-23"), ("04-04", "04-06"), ("05-01", "05-05"), ("06-19", "06-21"), ("09-25", "09-27"), ("10-01", "10-07")],
           ["01-04", "02-14", "02-28", "05-09", "09-20", "10-10"]),
    2027: ("202611/content_7085102.htm", [("01-01", "01-03"), ("02-05", "02-13"), ("04-03", "04-05"), ("05-01", "05-05"), ("06-09", "06-09"), ("09-15", "09-15"), ("10-01", "10-07")],
           ["01-31", "02-14", "05-08", "09-26", "10-09"]),
}


def dates_between(first, last):
    return (first + timedelta(days=offset) for offset in range((last - first).days + 1))


def holidays():
    return [{
        "year": year, "url": f"https://www.gov.cn/zhengce/zhengceku/{notice}",
        "off": [day.isoformat() for start, end in periods for day in dates_between(
            date.fromisoformat(f"{year}-{start}"), date.fromisoformat(f"{year}-{end}"))],
        "work": [f"{year}-{day}" for day in work],
    } for year, (notice, periods, work) in NOTICES.items()]


def _iso_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请选择有效日期")
    return date.fromisoformat(value).isoformat()


def validate(settings):
    start, end = settings.get("start"), settings.get("end")
    if not all(isinstance(value, str) and CLOCK.fullmatch(value) for value in (start, end)) or end <= start:
        raise ValueError("请填写有效的上下班时间，下班时间需要晚于上班时间")
    effective = _iso_day(settings.get("effectiveDate"))
    days, overrides = settings.get("workdays"), settings.get("overrides")
    if not isinstance(days, list) or not days or any(type(day) is not int or not 1 <= day <= 7 for day in days):
        raise ValueError("请至少选择一个常规工作日")
    if not isinstance(overrides, list) or len(overrides) > 400:
        raise ValueError("公司放假或补班最多 400 个日期")
    results = {}
    for row in overrides:
        if not isinstance(row, dict) or row.get("type") not in ("off", "work"):
            raise ValueError("请选择放假或补班")
        day, note = _iso_day(row.get("date")), row.get("note", "")
        if day in results or day < effective or not isinstance(note, str) or len(note) > 200:
            raise ValueError("调整日期不能重复或早于生效日期，备注最多 200 字")
        results[day] = {"date": day, "type": row["type"], "note": note.strip()}
    return {"start": start, "end": end, "effectiveDate": effective, "workdays": sorted(set(days)),
            "overrides": sorted(results.values(), key=lambda row: row["date"])}


def company_calendar(first_day, last_day):
    remaining = set(dates_between(first_day, last_day))
    calendar = {}
    notices = holidays()
    official = {day: "off" for row in notices for day in row["off"]}
    official.update({day: "work" for row in notices for day in row["work"]})
    versions = CrmBusinessSettingVersion.objects.filter(key=KEY).values_list("settings", flat=True)
    for rules in versions:
        effective = date.fromisoformat(rules["effectiveDate"])
        overrides = {row["date"]: row["type"] for row in rules["overrides"]}
        for day in [day for day in remaining if day >= effective]:
            key = day.isoformat()
            calendar[key] = {
                "work": overrides.get(key, official.get(key, "work" if day.isoweekday() in rules["workdays"] else "off")) == "work",
                "start": rules["start"] + ":00", "end": rules["end"] + ":00",
            }
            remaining.remove(day)
        if not remaining:
            break
    return calendar


def company_schedule(first_day, last_day):
    calendar = company_calendar(first_day, last_day)
    return {day for day, rule in calendar.items() if not rule["work"]}, set(calendar)


def company_abnormal_days(user_ids, calendar):
    from . import views

    rules = {date.fromisoformat(day): rule for day, rule in calendar.items() if rule["work"]}
    result = {user_id: set() for user_id in user_ids}
    if not rules or not user_ids:
        return result
    first_day, last_day = min(rules), max(rules)
    on_duty, off_duty = DingTalkAttendanceRecord.CHECK_TYPE_ON_DUTY, DingTalkAttendanceRecord.CHECK_TYPE_OFF_DUTY
    punches, days_with_records = {}, set()
    for user_id, day, kind, stamp, label in DingTalkAttendanceRecord.objects.filter(
        user_id__in=user_ids, record_date__range=(first_day, last_day),
        check_type__in=(on_duty, off_duty),
    ).values_list("user_id", "record_date", "check_type", "actual_check_time", "label").order_by("actual_check_time"):
        days_with_records.add((user_id, day))
        if stamp is None or label not in views.VALID_DINGTALK_ATTENDANCE_LABELS:
            continue
        key = (user_id, day, kind)
        clock = timezone.localtime(stamp).strftime("%H:%M:%S")
        if kind == on_duty:
            punches.setdefault(key, clock)
        else:
            punches[key] = clock

    leaves = {user_id: [] for user_id in user_ids}
    for user_id, start, end in DingTalkLeaveRecord.objects.filter(
        user_id__in=user_ids, start_time__lte=views._day_boundary(last_day)[1],
        end_time__gte=views._day_boundary(first_day)[0],
    ).values_list("user_id", "start_time", "end_time"):
        leaves[user_id].append((timezone.localtime(start).isoformat(timespec="seconds")[:19],
                                timezone.localtime(end).isoformat(timespec="seconds")[:19]))

    for user_id in user_ids:
        for day, rule in rules.items():
            if (user_id, day) not in days_with_records:
                continue
            key = day.isoformat()
            arrival, departure = punches.get((user_id, day, on_duty)), punches.get((user_id, day, off_duty))
            start, end = rule["start"], rule["end"]
            unexcused = lambda clock: all(not start_at <= f"{key}T{clock}" <= end_at for start_at, end_at in leaves[user_id])
            if ((arrival is None or arrival > start) and unexcused(start) or
                    (departure is None or departure < end) and unexcused(end)):
                result[user_id].add(key)
    return result


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def attendance_rules(request):
    from . import views

    result = business_setting_response(request, KEY, validate, DEFAULT, extras={"holidays": holidays()})
    if result.status_code == 200 and request.method == "PUT":
        transaction.on_commit(views._invalidate_attendance_calendar_result_cache)
    return result
