"""The current Mall review round, shared by statistics and product transfers."""
from django.db.models import Case, CharField, OuterRef, Subquery, Value, When
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast

from ..audit.models import AuditLog
from .models import DevelopmentRequirement


def latest_review_round():
    return AuditLog.objects.filter(
        object_type="requirement", object_id=Cast(OuterRef("pk"), CharField()),
        action__in=("review", "resubmit"),
    ).annotate(stage_text=KeyTextTransform("stage", "after_values")).order_by("-created_at", "-pk")


def with_current_review_result(queryset):
    latest = latest_review_round()
    return queryset.annotate(
        round_action=Subquery(latest.values("action")[:1]),
        round_stage=Subquery(latest.values("stage_text")[:1], output_field=CharField()),
    ).annotate(stat_review_result=Case(
        When(origin__review_result_preserved=True, then="origin__preserved_review_result"),
        When(stage=DevelopmentRequirement.STAGE_PENDING_REVIEW, then=Value("待审核")),
        When(round_action="review", round_stage__in=(
            DevelopmentRequirement.STAGE_UNSCHEDULED, DevelopmentRequirement.STAGE_SCHEDULED,
        ), then=Value("通过")),
        When(round_action="review", round_stage=DevelopmentRequirement.STAGE_REJECTED, then=Value("驳回")),
        default=Value(None), output_field=CharField(),
    ))


def current_review_result(requirement_id):
    return with_current_review_result(
        DevelopmentRequirement.all_objects.filter(pk=requirement_id),
    ).values_list("stat_review_result", flat=True).get()
