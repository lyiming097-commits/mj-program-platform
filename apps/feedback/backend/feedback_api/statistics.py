"""Monthly proposal counts by creator and actual completion submitter."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from django.db.models import Count, F, Max, OuterRef, Q, Subquery
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import FeedbackItem, FeedbackProcessRecord
from .views import _ensure_app_access, _error, _workflow_state_filter

BEIJING = ZoneInfo("Asia/Shanghai")
CREATOR_DEFAULTS = ("processing", "completed", "archived")
COMPLETER_DEFAULTS = ("completed", "archived")
STATES = tuple(value for value, _label in FeedbackItem.WORKFLOW_STATE_CHOICES)


def _states(params, key, defaults):
    if key not in params:
        return list(defaults)
    raw = ",".join(params.getlist(key))
    if raw in {"", "none"}:
        return []
    values = {value.strip() for value in raw.split(",")}
    if not values <= set(STATES):
        raise ValueError("无效的统计状态")
    return [value for value in STATES if value in values]


def _state_filter(states):
    query = Q(pk__in=[])
    for state in states:
        query |= _workflow_state_filter(state)
    return query


def _categories(params):
    if "categoryIds" not in params:
        return None
    raw = ",".join(params.getlist("categoryIds"))
    if raw in {"", "none"}:
        return []
    values = set()
    for value in raw.split(","):
        value = value.strip()
        if not re.fullmatch(r"[1-9]\d{0,18}", value):
            raise ValueError("无效的问题分类")
        number = int(value)
        if number > 9223372036854775807:
            raise ValueError("无效的问题分类")
        values.add(number)
        if len(values) > 100:
            raise ValueError("问题分类最多选择 100 项")
    return sorted(values)


def _group(queryset, user_field, name_field, states):
    if not states:
        return []
    rows = (
        queryset.filter(_state_filter(states)).exclude(**{user_field: ""})
        .order_by().values(user_field)
        .annotate(
            person_name=Max(name_field), total=Count("pk"),
            **{f"count_{state}": Count("pk", filter=_workflow_state_filter(state)) for state in states},
        )
        .order_by("-total", "person_name", user_field)
    )
    return [
        {
            "userId": row[user_field], "name": row["person_name"] or row[user_field],
            "total": row["total"],
            "counts": {state: row[f"count_{state}"] for state in states},
        }
        for row in rows
    ]


def _with_completion(queryset):
    # Confirmation/archiving is performed by the creator. Only a completion
    # submission identifies the completer. A return invalidates that submission;
    # resubmission replaces it, even if it happens in a different calendar month.
    completion_or_return = FeedbackProcessRecord.objects.filter(item_id=OuterRef("pk")).filter(
        Q(action__in=[FeedbackProcessRecord.ACTION_COMPLETED, FeedbackProcessRecord.ACTION_RETURNED,
                      FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED])
        | (
            Q(action=FeedbackProcessRecord.ACTION_LEGACY_TRANSITION)
            & ~Q(from_stage=F("to_stage"))
            & Q(to_stage__in=["completed", "processing", "review"])
        )
    ).order_by("-created_at", "-id")
    return queryset.annotate(
        completion_stage=Subquery(completion_or_return.values("to_stage")[:1]),
        completion_at=Subquery(completion_or_return.values("created_at")[:1]),
        completer_user_id=Subquery(completion_or_return.values("actor_user_id")[:1]),
        completer_name=Subquery(completion_or_return.values("actor_name")[:1]),
    ).filter(completion_stage="completed", completer_user_id__isnull=False)


@require_GET
def feedback_statistics(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    month = request.GET.get("month", timezone.now().astimezone(BEIJING).strftime("%Y-%m"))
    try:
        if not re.fullmatch(r"[1-9]\d{3}-(?:0[1-9]|1[0-2])", month):
            raise ValueError
        year, number = (int(value) for value in month.split("-"))
        if year >= 9999:
            raise ValueError
        start = datetime(year, number, 1, tzinfo=BEIJING)
        end = datetime(year + (number == 12), number % 12 + 1, 1, tzinfo=BEIJING)
        creator_states = _states(request.GET, "creatorStates", CREATOR_DEFAULTS)
        completer_states = _states(request.GET, "completerStates", COMPLETER_DEFAULTS)
        category_ids = _categories(request.GET)
    except (TypeError, ValueError):
        return _error("统计月份、状态或问题分类格式无效", status=400, code="INVALID_STATISTICS_QUERY")

    active = FeedbackItem.objects.filter(deleted_at__isnull=True)
    if category_ids is not None:
        active = active.filter(category_id__in=category_ids)
    creators = _group(
        active.filter(created_at__gte=start, created_at__lt=end),
        "creator_user_id", "creator_name", creator_states,
    )
    completers = _group(
        _with_completion(active).filter(completion_at__gte=start, completion_at__lt=end),
        "completer_user_id", "completer_name", completer_states,
    )
    response = JsonResponse({
        "month": month, "timezone": "Asia/Shanghai",
        "creatorStates": creator_states, "completerStates": completer_states,
        "categoryIds": category_ids,
        "creators": creators, "completers": completers,
    })
    response["Cache-Control"] = "private, no-store"
    return response
