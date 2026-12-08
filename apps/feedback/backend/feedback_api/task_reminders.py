"""Working-day task follow-ups, using the existing durable Xiaozhi outbox."""
from html import escape
from urllib.parse import urlencode

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .daily_summary import BEIJING
from .models import (FeedbackDeadlineExtension, FeedbackItem, FeedbackNotification,
                     FeedbackReminderSchedule, FeedbackReminderState)
from .org_client import get_auth_organization_snapshot
from .reminder_calendar import confirmation_due, is_workday, supervisor_ids, workdays_after

ACTIVE_STAGES = ("review", "processing", "completed", "leader_intervention")
LABELS = {"review": "任务待接收", "overdue": "任务已逾期，请处理或申请延期",
          "confirmation": "任务待确认", "intervention": "任务待介入处理", "extension": "延期日期待认可"}


def card(item, kind, *, extension=None):
    label = ("放弃申请待确认" if item.pending_abort_record_id else "任务完成待确认") if kind == "confirmation" else LABELS[kind]
    title = "【我要提议】" + label
    detail = f"预计完成日期：{extension.requested_date}" if extension else f"负责人：{item.assignee_name}"
    return {"type": "actionCard", "title": title,
            "contentHtml": f"<h3>{escape(title)}</h3><p>标题：{escape(item.title)}</p><p>{escape(detail)}</p>",
            "buttons": [{"title": "前往处理", "url": settings.FEEDBACK_PORTAL_URL.rstrip("/") + "/?" +
                         urlencode({"app": "feedback", "itemId": item.pk})}]}


def enqueue(item, kind, recipients, event, *, extension=None, now=None):
    count = 0
    for user_id in sorted(set(recipients) - {""}):
        _, created = FeedbackNotification.objects.get_or_create(event_key=event, user_id=user_id,
            defaults={"item_id": item.pk, "action": "task_reminder", "message": card(item, kind, extension=extension),
                      "next_attempt_at": now or timezone.now()})
        count += int(created)
    return count


def close_extensions(item, *, now=None):
    """Called under the task lock, in the same transaction as completion."""
    FeedbackDeadlineExtension.objects.filter(item=item, status="pending").update(
        status="closed", decided_at=now or timezone.now())
    # Unsent follow-ups cease immediately. Uncertain deliveries still need
    # reconciliation with their original UUID; delivery_current prevents resend.
    FeedbackNotification.objects.filter(item_id=item.pk, action="task_reminder", status="pending", attempts=0).update(status="cancelled")


def _first_transition(item, actions):
    return (item.process_records.filter(action__in=actions).order_by("created_at", "pk")
            .values_list("created_at", flat=True).first()) or item.created_at


def _enqueue_task(item, today, now, organization):
    extension = item.deadline_extensions.filter(status="pending").first()
    state, _ = FeedbackReminderState.objects.get_or_create(item=item)
    def leader():
        departments, employees, _ = organization()
        return supervisor_ids(item.assignee_user_id, departments, employees)
    if item.workflow_stage == "leader_intervention":
        state.intervention_started_at = state.intervention_started_at or _first_transition(item, ["intervention_requested"])
        if not confirmation_due(state.intervention_started_at, today):
            state.save()
            return 0
        kind, recipients = "intervention", {item.intervention_user_id}
    elif item.pending_abort_record_id or item.workflow_stage == "completed":
        state.confirmation_started_at = state.confirmation_started_at or _first_transition(item, ["completed", "abort_requested", "intervention_abandoned"])
        if not confirmation_due(state.confirmation_started_at, today):
            state.save()
            return 0
        kind, recipients = "confirmation", {item.creator_user_id}
    elif extension:
        kind, recipients = "extension", {item.creator_user_id}
        if confirmation_due(extension.created_at, today):
            recipients |= leader() | {item.assignee_user_id}
    elif item.workflow_stage == "review":
        state.review_started_at = state.review_started_at or item.created_at
        elapsed = workdays_after(state.review_started_at.astimezone(BEIJING).date(), today)
        if elapsed < 2:
            state.save()
            return 0
        kind, recipients = "review", {item.assignee_user_id}
        state.review_first_on = state.review_first_on or today
        if workdays_after(state.review_first_on, today) >= 1:
            recipients |= leader()
    else:
        # Only a recognized postponement replaces the original expected date.
        approved = item.deadline_extensions.filter(status="approved").order_by("-pk").first()
        deadline = approved.requested_date if approved else item.expected_completion_date
        if not deadline or deadline >= today:
            return 0
        if state.overdue_deadline != deadline:
            state.overdue_deadline, state.overdue_first_on = deadline, None
        if state.overdue_first_on is None:
            state.overdue_first_on = today
        kind, recipients = "overdue", {item.assignee_user_id}
        if workdays_after(state.overdue_first_on, today) >= 1:
            recipients |= leader()
    state.save()
    identity = f"{item.pk}:{extension.pk}" if kind == "extension" else str(item.pk)
    return enqueue(item, kind, recipients, f"task-reminder:{kind}:{identity}:{today}", extension=extension, now=now)


def enqueue_due_task_reminders(*, now=None, organization=None):
    now = now or timezone.now()
    local = now.astimezone(BEIJING)
    today = local.date()
    if local.hour < 9 or not is_workday(today):
        return 0
    schedule, _ = FeedbackReminderSchedule.objects.get_or_create(pk=1)
    if schedule.last_run_on and schedule.last_run_on >= today:
        return 0
    snapshot = organization
    def load_organization():
        nonlocal snapshot
        if snapshot is None:
            snapshot = get_auth_organization_snapshot()
        return snapshot
    with transaction.atomic():
        schedule = FeedbackReminderSchedule.objects.select_for_update().get(pk=1)
        if schedule.last_run_on and schedule.last_run_on >= today:
            return 0
        count = 0
        ids = FeedbackItem.objects.filter(deleted_at__isnull=True, workflow_stage__in=ACTIVE_STAGES,
            workflow_status="active").order_by("pk").values_list("pk", flat=True)
        for item_id in ids.iterator(chunk_size=200):
            item = FeedbackItem.objects.select_for_update().get(pk=item_id)
            if item.deleted_at or item.workflow_status != "active" or item.workflow_stage not in ACTIVE_STAGES:
                continue
            count += _enqueue_task(item, today, now, load_organization)
        schedule.last_run_on = today
        schedule.save(update_fields=["last_run_on"])
        return count


def delivery_current(row):
    """Do not send stale business prompts after completion or on holidays."""
    if row.action != "task_reminder":
        return True
    item = FeedbackItem.objects.filter(pk=row.item_id, deleted_at__isnull=True, workflow_status="active").first()
    if not item or item.workflow_stage not in ACTIVE_STAGES:
        return False
    local = timezone.now().astimezone(BEIJING)
    if local.hour < 9 or not is_workday(local.date()):
        return False
    parts = row.event_key.split(":")
    if parts[0] == "task-reminder":
        kind = parts[1]
        if parts[-1] != local.date().isoformat():
            return False
        pending = bool(item.pending_abort_record_id)
        if kind == "extension":
            extension = item.deadline_extensions.filter(status="pending").first()
            if (item.workflow_stage != "processing" or pending or not extension
                    or len(parts) != 5 or str(extension.pk) != parts[-2]):
                return False
            if row.user_id == item.creator_user_id:
                return True
            if not confirmation_due(extension.created_at, local.date()):
                return False
            if row.user_id == item.assignee_user_id:
                return True
            departments, employees, _ = get_auth_organization_snapshot()
            return row.user_id in supervisor_ids(item.assignee_user_id, departments, employees)
        if kind == "confirmation":
            return (pending or item.workflow_stage == "completed") and row.user_id == item.creator_user_id
        if kind == "intervention":
            return item.workflow_stage == "leader_intervention" and row.user_id == item.intervention_user_id
        if kind == "review":
            if item.workflow_stage != "review" or pending:
                return False
        else:
            approved = item.deadline_extensions.filter(status="approved").order_by("-pk").first()
            deadline = approved.requested_date if approved else item.expected_completion_date
            if (item.workflow_stage != "processing" or pending or not deadline or deadline >= local.date()
                    or item.deadline_extensions.filter(status="pending").exists()):
                return False
        if row.user_id == item.assignee_user_id:
            return True
        state = FeedbackReminderState.objects.filter(item=item).first()
        first_on = (state.review_first_on if kind == "review" else state.overdue_first_on) if state else None
        if not first_on or workdays_after(first_on, local.date()) < 1:
            return False
        departments, employees, _ = get_auth_organization_snapshot()
        return row.user_id in supervisor_ids(item.assignee_user_id, departments, employees)
    return True
