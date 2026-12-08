"""Mall proposal statistics and separate, whitelist-only statistics exclusions."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Case, CharField, Count, DateTimeField, Max, Q, Subquery, Value, When
from django.utils import timezone
from rest_framework import serializers

from ..access.permission_service import scope_requirement_queryset, scope_software_defect_queryset
from ..audit.models import AuditLog
from ..shared.audit import record_audit_change
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.services import actor_id
from .models import DevelopmentRequirement, RequirementOrigin
from .review_results import latest_review_round, with_current_review_result


BEIJING = ZoneInfo("Asia/Shanghai")
UNKNOWN_SUBMITTER = "__unknown__"
REVIEW_RESULTS = ("待审核", "通过", "驳回")
MULTI_FILTERS = ("submitterId", "handlerId", "reviewResult", "currentStage")


class MallStatisticsFilterSerializer(serializers.Serializer):
    submitterId = serializers.ListField(child=serializers.CharField(max_length=64), required=False)
    handlerId = serializers.ListField(child=serializers.CharField(max_length=64), required=False)
    reviewResult = serializers.ListField(child=serializers.ChoiceField(choices=REVIEW_RESULTS), required=False)
    currentStage = serializers.ListField(child=serializers.ChoiceField(choices=DevelopmentRequirement.STAGE_CHOICES), required=False)
    submittedFrom = serializers.DateField(required=False)
    submittedTo = serializers.DateField(required=False)
    handledFrom = serializers.DateField(required=False)
    handledTo = serializers.DateField(required=False)

    def validate(self, values):
        for prefix, label in (("submitted", "提交"), ("handled", "处理")):
            start, end = values.get(f"{prefix}From"), values.get(f"{prefix}To")
            if start and end and start > end:
                raise serializers.ValidationError(f"{label}开始日期不能晚于结束日期")
            if end:
                try:
                    end + timedelta(days=1)
                except OverflowError:
                    raise serializers.ValidationError(f"{label}结束日期超出支持范围")
        return values


def statistics_queryset(request):
    base = (DevelopmentRequirement.all_objects.filter(
        origin__origin_app=RequirementOrigin.ORIGIN_MAIJIE_MALL,
        origin__statistics_excluded_at__isnull=True,
    )
      .only("id", "requirement_no", "created_by_user_id", "created_by_name_snapshot", "created_at", "stage"))
    from ..software_defects.models import SoftwareDefect
    hardware_ids = scope_requirement_queryset(request, base).values("pk")
    software_ids = scope_software_defect_queryset(request, SoftwareDefect.all_objects.all()).values("pk")
    visible = base.filter(Q(pk__in=hardware_ids) | Q(logical_identity__active_kind="software", logical_identity__software_id__in=software_ids))
    visible = visible.annotate(stat_current_stage=Case(
        When(logical_identity__active_kind="software", then="logical_identity__software__stage"),
        default="stage", output_field=CharField(),
    ), stat_deleted_at=Case(
        When(logical_identity__active_kind="software", then="logical_identity__software__deleted_at"),
        default="deleted_at", output_field=DateTimeField(),
    ))
    # A resubmission invalidates earlier reviews. Only the latest round action
    # is read by SQL; full content reconstruction remains limited to this page.
    latest = latest_review_round()
    visible = with_current_review_result(visible)
    for field, audit_field, output_field in (
        ("stat_handler_id", "actor_user_id", CharField()),
        ("stat_handler_name", "actor_name_snapshot", CharField()),
        ("stat_handled_at", "created_at", DateTimeField()),
    ):
        visible = visible.annotate(**{field: Case(
            When(stat_review_result="待审核", then=Value(None)),
            When(round_action="review", then=Subquery(latest.values(audit_field)[:1])),
            default=Value(None), output_field=output_field,
        )})
    # Apply the statistics scope before pagination, summaries and candidates.
    # The underlying requirements and their audit history remain untouched.
    return visible.filter(stat_review_result__in=REVIEW_RESULTS)


def require_statistics_delete_permission(request):
    source = raw_request(request)
    if not getattr(source, "auth_user_id", "") or getattr(source, "auth_can_use_system_admin", False) is not True:
        raise DomainError("仅系统白名单人员可以删除统计记录", code="HTTP_403", status_code=403)


@transaction.atomic
def exclude_statistics(*, requirement_id, request):
    require_statistics_delete_permission(request)
    origin = RequirementOrigin.objects.select_for_update().filter(
        requirement_id=requirement_id, origin_app=RequirementOrigin.ORIGIN_MAIJIE_MALL,
    ).first()
    if origin is None:
        raise DomainError("统计记录不存在", code="HTTP_404", status_code=404)
    require_statistics_delete_permission(request)
    if origin.statistics_excluded_at is None:
        origin.statistics_excluded_at = timezone.now()
        origin.statistics_excluded_by_user_id = actor_id(request)
        origin.save(update_fields=["statistics_excluded_at", "statistics_excluded_by_user_id"])
        record_audit_change(
            request, object_type="requirement", object_id=requirement_id,
            object_label_snapshot=origin.requirement.title, action="exclude_statistics",
            summary=f"删除商城提议统计：{origin.requirement.requirement_no}",
            before={"statisticsExcluded": False}, after={"statisticsExcluded": True},
        )
    return {"ok": True, "id": origin.requirement_id, "excluded": True}


def filter_statistics(queryset, params):
    data = dict(params.items())
    for key in MULTI_FILTERS:
        raw = params.getlist(key) if hasattr(params, "getlist") else params.get(key, [])
        if isinstance(raw, str):
            raw = [raw]
        data[key] = list(dict.fromkeys(value for value in raw if value != ""))
    serializer = MallStatisticsFilterSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    if values.get("submitterId"):
        queryset = queryset.filter(created_by_user_id__in=["" if value == UNKNOWN_SUBMITTER else value for value in values["submitterId"]])
    for key, field in (("handlerId", "stat_handler_id"), ("reviewResult", "stat_review_result"), ("currentStage", "stat_current_stage")):
        if values.get(key):
            queryset = queryset.filter(**{f"{field}__in": values[key]})
    for prefix, field in (("submitted", "created_at"), ("handled", "stat_handled_at")):
        if values.get(f"{prefix}From"):
            queryset = queryset.filter(**{f"{field}__gte": datetime.combine(values[f"{prefix}From"], time.min, BEIJING)})
        if values.get(f"{prefix}To"):
            queryset = queryset.filter(**{f"{field}__lt": datetime.combine(values[f"{prefix}To"] + timedelta(days=1), time.min, BEIJING)})
    return queryset.order_by("-created_at", "-pk")


def statistics_facet_counts(visible, params):
    result = {}
    for key, field in (("submitterId", "created_by_user_id"), ("handlerId", "stat_handler_id"),
                       ("reviewResult", "stat_review_result"), ("currentStage", "stat_current_stage")):
        other = params.copy()
        other.pop(key, None)
        rows = filter_statistics(visible, other).order_by().values(field).annotate(count=Count("pk", distinct=True))
        values = {}
        total = 0
        for row in rows:
            total += row["count"]
            value = row[field]
            if key == "submitterId":
                value = value or UNKNOWN_SUBMITTER
            if value is not None:
                values[str(value)] = values.get(str(value), 0) + row["count"]
        result[key] = {"total": total, "values": values}
    return result


def statistics_filter_options(visible):
    states = list(visible.order_by().values("stat_review_result", "stat_current_stage").distinct())
    handlers = visible.exclude(stat_handler_id__isnull=True).exclude(stat_handler_id="").order_by().values(
        "stat_handler_id",
    ).annotate(name=Max("stat_handler_name")).order_by("name", "stat_handler_id")
    return {
        "reviewResults": [value for value in REVIEW_RESULTS if any(row["stat_review_result"] == value for row in states)],
        "currentStages": [value for value, _ in DevelopmentRequirement.STAGE_CHOICES if any(row["stat_current_stage"] == value for row in states)],
        "handlers": [{"handlerId": row["stat_handler_id"], "handlerName": row["name"] or row["stat_handler_id"]} for row in handlers],
    }


def submitter_summary(queryset):
    # Group by identity only: a renamed employee must not become two proposers.
    return [{
        "submitterId": row["created_by_user_id"] or UNKNOWN_SUBMITTER,
        "submitterName": row["name"] or row["created_by_user_id"] or "未记录提交人",
        "count": row["count"],
        "approvedCount": row["approved_count"],
    } for row in queryset.order_by().values("created_by_user_id").annotate(
        count=Count("pk", distinct=True),
        approved_count=Count("pk", filter=Q(stat_review_result="通过"), distinct=True),
        name=Max("created_by_name_snapshot"),
    ).order_by("-count", "name", "created_by_user_id")]


def _content(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("title"), str):
        return None
    description = snapshot.get("summary", snapshot.get("description"))
    expected = snapshot.get("acceptanceCriteria", snapshot.get("expectedOutcome"))
    # Audit entries store changes, not full snapshots. Unknown fields must not
    # masquerade as intentionally empty content in a historical proposal.
    if not isinstance(description, str) or not isinstance(expected, str):
        return None
    return {
        "title": snapshot["title"],
        "description": description,
        "expectedOutcome": expected,
    }


def statistics_items(items):
    items = list(items)
    audits = defaultdict(list)
    if items:
        for audit in AuditLog.objects.filter(
            object_type="requirement", object_id__in=[str(item.pk) for item in items],
        ).only("object_id", "action", "actor_user_id", "actor_name_snapshot", "created_at", "before_values", "after_values").order_by("created_at", "pk"):
            audits[audit.object_id].append(audit)
    result = []
    for item in items:
        original, review, reviewed_content, review_reason = None, None, None, ""
        historical_state = {}
        creation_seen = False
        for audit in audits[str(item.pk)]:
            before = audit.before_values if isinstance(audit.before_values, dict) else {}
            after = audit.after_values if isinstance(audit.after_values, dict) else {}
            # Reconstruct only from recorded facts. Ordinary edits before the
            # review contribute; edits afterwards cannot alter the saved copy.
            for key, value in before.items():
                historical_state.setdefault(key, value)
            for key in before.keys() - after.keys():
                historical_state.pop(key, None)
            historical_state.update(after)
            if audit.action == "create" and not creation_seen:
                original = _content(after)
                creation_seen = True
            elif audit.action == "resubmit":
                review = None
                reviewed_content, review_reason = None, ""
            elif audit.action == "review":
                review = audit
                reviewed_content = _content(historical_state)
                review_reason = str(historical_state.get("rejectionReason", "") or "")
        review_result = item.stat_review_result
        if review_result == "待审核":
            review = None
        result.append({
            "id": item.pk,
            "requirementNo": item.requirement_no,
            "submitterId": item.created_by_user_id or UNKNOWN_SUBMITTER,
            "submitterName": item.created_by_name_snapshot or item.created_by_user_id or "未记录提交人",
            "submittedAt": item.created_at.isoformat(),
            "submittedContent": original,
            "reviewResult": review_result,
            "currentStage": item.stat_current_stage,
            "isDeleted": item.stat_deleted_at is not None,
            "rejectionReason": review_reason if review and review_result == "驳回" else "",
            "handlerId": review.actor_user_id if review else None,
            "handlerName": (review.actor_name_snapshot or review.actor_user_id or "历史未记录") if review else None,
            "handledAt": review.created_at.isoformat() if review else None,
            "processedContent": reviewed_content if review else None,
        })
    return result
