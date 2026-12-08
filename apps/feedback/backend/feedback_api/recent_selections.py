from django.db.models import Max
from django.utils import timezone

from .models import FeedbackCategory, FeedbackItem, FeedbackRecentSelection


def remember_feedback_selections(user_id, item, payload):
    """Called inside the successful form-save transaction, under the effective user."""
    if not user_id:
        return
    for field, payload_key, value in (
        ("category", "categoryId", item.category_id),
        ("assignee", "assigneeUserId", item.assignee_user_id),
    ):
        if payload_key in payload and value:
            FeedbackRecentSelection.objects.update_or_create(
                user_id=user_id, field=field, value=str(value),
                defaults={"used_at": timezone.now()},
            )


def recent_feedback_selections(user_id, employees):
    categories = {str(row.pk): {"id": row.pk, "name": row.name} for row in FeedbackCategory.objects.all()}
    assignees = {str(row["userId"]): row for row in employees if row.get("userId")}
    result = {}
    for field, item_field, available in (
        ("category", "category_id", categories),
        ("assignee", "assignee_user_id", assignees),
    ):
        selected = list(
            FeedbackRecentSelection.objects.filter(user_id=user_id, field=field, value__in=available)
            .order_by("-used_at", "-id").values_list("value", flat=True)[:3]
        )
        if len(selected) < 3:
            # Existing accounts can use their saved proposals immediately. New
            # selections are recorded separately so later transfers/edits by
            # other people cannot reorder the user's remembered choices.
            previous = (
                FeedbackItem.objects.filter(creator_user_id=user_id, deleted_at__isnull=True)
                .filter(**{f"{item_field}__in": available})
                .exclude(**{f"{item_field}__in": selected})
                .order_by().values(item_field).annotate(last_used=Max("created_at"))
                .order_by("-last_used", item_field)[:3 - len(selected)]
            )
            selected.extend(str(row[item_field]) for row in previous)
        result[field] = [available[value] for value in selected]
    return result
