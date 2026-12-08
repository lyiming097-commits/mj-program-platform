"""Date checkpoints are independent inbox events, never work-plan positions."""
import logging

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .models import TaskItem, TaskReminder
from .task_timeline_periods import TERMINAL_STAGES

CHECKPOINT_DAYS = 10
NEAR_DEADLINE_DAYS = (7, 5, 4, 3, 2, 1)
SCHEDULE_KINDS = ("deadline", "progress")
logger = logging.getLogger(__name__)


def is_checkpoint_day(remaining):
    return remaining is not None and (remaining <= 0 or remaining % CHECKPOINT_DAYS == 0 or remaining in NEAR_DEADLINE_DAYS)


def checkpoint_reason(remaining, role):
    timing = f"距要求完成还有 {remaining} 天" if remaining > 0 else "今天到期" if remaining == 0 else f"已逾期 {-remaining} 天"
    return timing + ("，请登记进展" if role == "assignee" else "，请关注任务进展")


def is_progress_checkpoint_day(remaining):
    return remaining is not None and remaining > 0 and remaining % CHECKPOINT_DAYS == 0


def reminder_requires_progress(reminder):
    """The obligation belongs to the fired event, not the task's live deadline."""
    if reminder.kind not in SCHEDULE_KINDS:
        return False
    if reminder.deadline_date and reminder.milestone_date:
        return is_progress_checkpoint_day((reminder.deadline_date - reminder.milestone_date).days)
    return reminder.kind == "progress"


def generate_checkpoints(*, owner=None, today=None):
    """Generate today's ten-day or near-deadline checkpoint; never backfill history.

    The worker serves offline users. A bounded, owner-scoped call on inbox reads
    also makes a newly set deadline visible without waiting for the worker.
    Stable event keys make the two paths and concurrent polls interchangeable.
    """
    today = today or timezone.localdate()
    tasks = TaskItem.objects.filter(is_task=True, is_deleted=False,
        estimated_completion_date__isnull=False, record_origin="local").exclude(workflow_stage__in=TERMINAL_STAGES)
    if owner:
        tasks = tasks.filter(Q(created_by_user_id=owner) | Q(assignee_user_id=owner))
    created = 0
    for candidate in tasks.only("id", "estimated_completion_date").iterator(chunk_size=200):
        if not is_checkpoint_day((candidate.estimated_completion_date - today).days):
            continue
        try:
            created += _generate_task_checkpoint(candidate.pk, today=today, owner=owner)
        except Exception:
            # A bad individual event must not suppress other users' reminders.
            # The task transaction has rolled back before logging and continuing.
            logger.exception("Task reminder checkpoint failed for task %s", candidate.pk)
    return created


def _generate_task_checkpoint(task_id, *, today, owner):
    from .task_reminders import create_reminder

    # Recheck under the task lock: a concurrent reassignment/deadline edit
    # must not create a stale event after its newer checkpoint was saved.
    with transaction.atomic():
        task = TaskItem.objects.select_for_update().filter(pk=task_id,
            is_task=True, is_deleted=False, estimated_completion_date__isnull=False, record_origin="local"
        ).exclude(workflow_stage__in=TERMINAL_STAGES).only("id", "created_by_user_id", "assignee_user_id",
                                                       "estimated_completion_date").first()
        if not task:
            return 0
        remaining = (task.estimated_completion_date - today).days
        if not is_checkpoint_day(remaining):
            return 0
        recipients = {task.created_by_user_id, task.assignee_user_id} - {""}
        if owner:
            recipients &= {owner}
        created = 0
        for recipient in recipients:
            role = "assignee" if recipient == task.assignee_user_id else "creator"
            kind = "progress" if is_progress_checkpoint_day(remaining) and role == "assignee" else "deadline"
            reason = checkpoint_reason(remaining, role)
            # One recipient gets one event per task/day even after deadline
            # edits. Preserve the original trigger and any recorded response.
            # Keep the deployed source/event key format for retry compatibility.
            event = f"{task.pk}:{task.estimated_completion_date}:{today}"
            existing = TaskReminder.objects.select_for_update().filter(
                task_id=task.pk, recipient_user_id=recipient, source_key="ten-day-checkpoint",
                milestone_date=today).order_by("pk").first()
            if existing:
                if not existing.response_data and not existing.dismissed_at and existing.scheduled_role != role:
                    original_remaining = (existing.deadline_date - existing.milestone_date).days
                    existing.kind = "progress" if is_progress_checkpoint_day(original_remaining) and role == "assignee" else "deadline"
                    existing.reason = checkpoint_reason(original_remaining, role)
                    existing.scheduled_role = role
                    existing.save(update_fields=["kind", "reason", "scheduled_role"])
                continue
            if remaining <= 0 and TaskReminder.objects.filter(task=task, recipient_user_id=recipient,
                source_key="ten-day-checkpoint", dismissed_at__isnull=True, scheduled_role=role,
                deadline_date=task.estimated_completion_date, milestone_date__gte=F("deadline_date")).exists():
                # Keep one outstanding overdue attention event until handled;
                # opening the app each day must not pile up identical notices.
                continue
            _, added = create_reminder(task, recipient, source="ten-day-checkpoint",
                event=event, reason=reason, user_id=recipient, actor_id="system:ten-day-checkpoint", kind=kind,
                milestone_date=today, deadline_date=task.estimated_completion_date,
                scheduled_role=role)
            created += int(added)
        return created
