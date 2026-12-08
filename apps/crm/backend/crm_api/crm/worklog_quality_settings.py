"""Reward configuration and a read-only projection of reviewed CRM visit logs."""

from collections import defaultdict
from datetime import timedelta

from django.db.models import F
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmWorkLogReviewEvent
from .business_settings import business_setting_response, read_business_setting
from .permissions import _crm_sales_org_items, crm_sales_org_source_memberships


QUALITY_SETTINGS_KEY = "worklog-quality"
QUALITY_SETTINGS_DEFAULT = {
    "enabled": False,
    "ratesByGrade": {"初级业务员": 3000, "中级业务员": 4000, "高级业务员": 0},
    "factors": {"高": 120, "中": 100, "低": 50},
}


def validate_quality_settings(settings):
    if type(settings.get("enabled")) is not bool:
        raise ValueError("请确认是否启用拜访奖励")
    values = {"enabled": settings["enabled"]}
    for key, maximum in (("ratesByGrade", 1000000), ("factors", 1000)):
        source = settings.get(key)
        if not isinstance(source, dict) or source.keys() != QUALITY_SETTINGS_DEFAULT[key].keys():
            raise ValueError("业务员级别或评分系数不完整")
        if any(type(value) is not int or not 0 <= value <= maximum for value in source.values()):
            raise ValueError("奖励基数及评分系数必须是范围内的非负整数")
        values[key] = source
    return values


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def worklog_quality_settings(request):
    return business_setting_response(request, QUALITY_SETTINGS_KEY, validate_quality_settings, QUALITY_SETTINGS_DEFAULT)


def _sales_grades(user_ids):
    items = _crm_sales_org_items()
    memberships = crm_sales_org_source_memberships(items)
    grades = defaultdict(set)
    for region in items:
        for department in region.get("departments", []):
            member_ids = user_ids & memberships.get(department["id"], set())
            member_ids -= set(department.get("excludedUserIds") or [])
            for user_id, grade in (department.get("memberSalesGrades") or {}).items():
                if user_id in member_ids and grade in QUALITY_SETTINGS_DEFAULT["ratesByGrade"]:
                    grades[user_id].add(grade)
    return {user_id: next(iter(values)) for user_id, values in grades.items() if len(values) == 1}


def estimate_reward(settings, grade, count, rating):
    rate = settings["ratesByGrade"].get(grade)
    if not settings["enabled"] or rate is None:
        return None, None
    base = count * rate
    factor = settings["factors"].get(rating)
    return base, (base * factor + 50) // 100 if factor is not None else None


def worklog_reward_ranking(request):
    from . import worklogs

    try:
        start = worklogs._parse_work_date(request.GET.get("start"))
        end = worklogs._parse_work_date(request.GET.get("end"))
        if end < start or (end - start) >= timedelta(days=366):
            raise worklogs.WorkLogPayloadError("请选择不超过一年的有效日期范围")
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))

    user_ids = {user_id for user_id in worklogs._work_log_candidate_user_ids()
                if worklogs._can_view_employee_work_logs(request, user_id, allow_attendance=False)}
    settings = read_business_setting(QUALITY_SETTINGS_KEY, QUALITY_SETTINGS_DEFAULT)
    rows = worklog_rewards(user_ids, start, end, settings)
    return JsonResponse({"items": list(rows.values()), "rewardRankingAvailable": True, "enabled": settings["enabled"]},
                        headers={"Cache-Control": "private, no-store"})


def worklog_rewards(user_ids, start, end, settings):
    """Return projections for user IDs already scoped by the caller."""
    from . import worklog_review as reviews

    grades = _sales_grades(user_ids)
    evidence_actions = reviews.QUALITY_EVIDENCE_ACTIONS
    rating_actions = reviews.QUALITY_RATING_ACTIONS
    events = CrmWorkLogReviewEvent.objects.filter(
        work_log__employee_user_id__in=user_ids,
        work_log__submitted_at__isnull=False,
        work_log__work_date__range=(start, min(end, timezone.localdate())),
        log_revision=F("work_log__revision"), action__in=(*evidence_actions, *rating_actions),
    ).order_by("pk").values_list("employee_user_id", "work_date", "action", "snapshot")
    logs = defaultdict(dict)
    for user_id, day, action, snapshot in events.iterator(chunk_size=200):
        logs[(user_id, day)]["evidence" if action in evidence_actions else "rating"] = snapshot

    rows = {}
    for (user_id, day), log in sorted(logs.items()):
        evidence = log.get("evidence")
        if not evidence:
            continue
        grade = grades.get(user_id, "")
        valid, _ = reviews._quality_customer_evidence(evidence)
        rating = log.get("rating", {}).get("qualityRating", "")
        _, reward = estimate_reward(settings, grade, len(valid), rating)
        row = rows.setdefault(user_id, {"userId": user_id, "grade": grade, "count": 0, "rewardCents": None, "days": []})
        row["count"] += len(valid)
        if reward is not None:
            row["rewardCents"] = (row["rewardCents"] or 0) + reward
        row["days"].append({"date": day.isoformat(), "count": len(valid), "rating": rating, "rewardCents": reward})
    return rows
