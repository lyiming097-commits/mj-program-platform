"""Shared schedule reads: batch/cache coalescing and bounded upstream traffic."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import tempfile
import time

import requests

from ..dingtalk.client import DingTalkAPIError


@contextmanager
def schedule_lock(name, timeout=8):
    # All gunicorn workers and CRM background jobs share the container's /tmp.
    path = f"{tempfile.gettempdir()}/crm-schedule-{hashlib.sha256(name.encode()).hexdigest()[:24]}.lock"
    with open(path, "a+") as stream:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise DingTalkAPIError("排班正在加载，请稍后重试")
                time.sleep(0.05)
        try:
            yield stream
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def wait_schedule_slot():
    # Smooth pacing across workers, below DingTalk's 40 requests/second quota.
    with schedule_lock("request-rate") as stream:
        stream.seek(0)
        try:
            previous = float(stream.read() or 0)
        except ValueError:
            previous = 0
        delay = min(0.075, max(0, previous + 0.075 - time.monotonic()))
        if delay:
            time.sleep(delay)
        stream.seek(0)
        stream.truncate()
        stream.write(str(time.monotonic()))
        stream.flush()


def request_schedule(payload):
    from . import views
    for attempt in range(3):
        wait_schedule_slot()
        try:
            response = requests.post(
                f"{views.DINGTALK_ATTENDANCE_SCHEDULE_LIST_BY_USERS_URL}?access_token={views._get_app_access_token()}",
                json=payload, timeout=8,
            )
            data = response.json()
        except (requests.RequestException, ValueError):
            if attempt < 2:
                time.sleep(1.1 * (attempt + 1))
                continue
            # Do not include requests' URL, which contains an access token.
            raise DingTalkAPIError("钉钉排班请求暂时失败，请稍后重试") from None
        code = str(data.get("errcode", "")) if isinstance(data, dict) else ""
        if response.status_code < 400 and code == "0":
            return data
        throttled = response.status_code == 429 or code in {"88", "90018"}
        transient = throttled or response.status_code >= 500
        if transient and attempt < 2:
            time.sleep(1.1 * (attempt + 1))
            continue
        raise DingTalkAPIError(
            "钉钉排班查询繁忙，请稍后重试" if throttled else "钉钉排班接口返回异常",
            detail={"errcode": code, "retryable": transient},
        )


def month_schedules(user_ids, month, first_day, last_day):
    from . import views
    from .company_attendance_rules import company_schedule
    ids = sorted(set(str(uid).strip() for uid in user_ids if str(uid).strip()))
    result, errors = {}, {}
    if not ids:
        return result, errors
    company_rest, company_days = company_schedule(first_day, last_day)
    if len(company_days) == (last_day - first_day).days + 1:
        return {uid: (set(company_rest), set(company_days)) for uid in ids}, errors

    def merge_company(rest, scheduled):
        return (rest - company_days) | company_rest, scheduled | company_days

    def read_cached(uid):
        raw = views._cache_get(f"crm:attendance:non_workdays:rest:v5:{uid}:{month}")
        try:
            value = json.loads(raw) if raw else None
        except (ValueError, TypeError):
            return None
        if not isinstance(value, dict) or not isinstance(value.get("items"), list) or not isinstance(value.get("scheduledItems"), list):
            return None
        rest, scheduled = set(value["items"]), set(value["scheduledItems"])
        views._fill_future_weekend_rest_days(first_day, last_day, rest, scheduled)
        return merge_company(rest, scheduled)

    for uid in ids:
        cached = read_cached(uid)
        if cached is not None:
            result[uid] = cached
    missing = [uid for uid in ids if uid not in result]
    if not missing:
        return result, errors
    try:
        with schedule_lock("month:" + month):
            # A calendar, a ranking or another worker may already be fetching it.
            pending = []
            for uid in missing:
                cached = read_cached(uid)
                if cached is not None:
                    result[uid] = cached
                else:
                    pending.append(uid)
            for chunk in views._chunked(pending, 20):
                try:
                    loaded = ({chunk[0]: views._load_dingtalk_schedule_month(chunk[0], first_day, last_day)}
                              if len(chunk) == 1 else views._load_dingtalk_schedule_month_for_users(chunk, first_day, last_day))
                    for uid in chunk:
                        if uid not in loaded:
                            errors[uid] = "排班返回不完整，请重试"
                            continue
                        rest, scheduled = loaded[uid]
                        views._fill_future_weekend_rest_days(first_day, last_day, rest, scheduled)
                        result[uid] = merge_company(rest, scheduled)
                        views._cache_set(f"crm:attendance:non_workdays:rest:v5:{uid}:{month}",
                            json.dumps({"items": sorted(rest), "scheduledItems": sorted(scheduled), "source": "dingtalk"}),
                            ttl=views.CRM_ATTENDANCE_SCHEDULE_CACHE_TTL)
                except DingTalkAPIError as exc:
                    errors.update({uid: str(exc) for uid in chunk})
    except DingTalkAPIError as exc:
        errors.update({uid: str(exc) for uid in missing if uid not in result})
    return result, errors


def batch_non_workdays(request):
    from datetime import datetime, timedelta
    from django.http import JsonResponse
    from . import views
    from .attendance_management import no_attendance_user_ids
    ids = list(dict.fromkeys(uid.strip() for uid in request.GET.get("visitorUserIds", "").split(",") if uid.strip()))
    if not ids or len(ids) > 100:
        return JsonResponse({"error": "每次请选择1至100位人员"}, status=400)
    # Check every requested person before reading any schedules.
    if any(not views._can_view_attendance_for_user(request, uid) for uid in ids):
        return views._crm_record_forbidden()
    month = request.GET.get("month", "").strip()
    try:
        first = datetime.strptime(month + "-01", "%Y-%m-%d").date()
        if first.strftime("%Y-%m") != month:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "month 必须为 YYYY-MM"}, status=400)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    exempt = no_attendance_user_ids(ids, first.year, first.month)
    days, errors = views._calendar_rest_days_for_users_month([uid for uid in ids if uid not in exempt], month, first, last)
    return JsonResponse({"scheduleBatchAvailable": True, "month": month,
        "itemsByUser": {**{uid: [] for uid in exempt}, **{uid: sorted(value) for uid, value in days.items()}},
        "errors": errors})
