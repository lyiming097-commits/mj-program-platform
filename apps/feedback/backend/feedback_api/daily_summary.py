"""One personal task summary each day at 09:00 Asia/Shanghai."""
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import FeedbackDailySummarySchedule, FeedbackItem, FeedbackNotification

BEIJING = ZoneInfo("Asia/Shanghai")
SUMMARY_TITLE = "【我要提议】你的每日任务统计"


def next_daily_summary_at(now):
    local = now.astimezone(BEIJING)
    scheduled = datetime.combine(local.date(), time(9), tzinfo=BEIJING)
    return scheduled if local < scheduled else scheduled + timedelta(days=1)


def personal_task_counts():
    counts = defaultdict(lambda: {"pendingAcceptance": 0, "pendingConfirmation": 0, "inProgress": 0})
    # One SQL statement gives a consistent snapshot, including when a task is
    # transferred/completed during the scan. Each task belongs to one bucket.
    rows = FeedbackItem.objects.filter(
        deleted_at__isnull=True,
        workflow_stage__in=["review", "processing", "completed", "leader_intervention"],
    ).exclude(workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED).order_by().values_list(
        "assignee_user_id", "creator_user_id", "workflow_stage", "pending_abort_record_id",
        "intervention_user_id",
    )
    for assignee, creator, stage, pending_abort, intervention_user in rows.iterator(chunk_size=2000):
        if stage == "leader_intervention":
            user_id, bucket = intervention_user, "pendingConfirmation"
        elif pending_abort or stage == "completed":
            user_id, bucket = creator, "pendingConfirmation"
        elif stage == "review":
            user_id, bucket = assignee, "pendingAcceptance"
        else:
            user_id, bucket = assignee, "inProgress"
        if user_id:
            counts[user_id][bucket] += 1
    return dict(counts)


def summary_card(counts):
    lines = [
        f"你有 <strong>{counts['pendingAcceptance']}</strong> 条任务待接收",
        f"你有 <strong>{counts['pendingConfirmation']}</strong> 条任务待确认",
        f"你有 <strong>{counts['inProgress']}</strong> 条任务进行中",
    ]
    return {
        "type": "actionCard",
        "title": SUMMARY_TITLE,
        "contentHtml": f"<h3>{SUMMARY_TITLE}</h3>" + "".join(f"<p>{line}</p>" for line in lines),
        "buttons": [{"title": "查看任务", "url": settings.FEEDBACK_PORTAL_URL.rstrip("/") + "/?app=feedback"}],
    }


def enqueue_due_daily_summary(*, now=None):
    now = now or timezone.now()
    # Cheap due check; the row is locked and checked again before any writes.
    if not FeedbackDailySummarySchedule.objects.filter(pk=1, next_run_at__lte=now).exists():
        return 0
    with transaction.atomic():
        schedule = FeedbackDailySummarySchedule.objects.select_for_update().get(pk=1)
        if schedule.next_run_at > now:
            return 0
        local = now.astimezone(BEIJING)
        next_run = next_daily_summary_at(now)
        if local.hour < 9:
            # After a long outage, do not send yesterday's missed summary before
            # today's scheduled time. No historical dates are replayed.
            schedule.next_run_at = next_run
            schedule.save(update_fields=["next_run_at"])
            return 0
        event_key = f"daily-summary:{local.date().isoformat()}"
        notifications = [
            FeedbackNotification(
                event_key=event_key, item_id=None, action="daily_summary",
                user_id=user_id, message=summary_card(counts), next_attempt_at=now,
            )
            for user_id, counts in personal_task_counts().items()
            if any(counts.values())
        ]
        # The cursor lock serializes schedulers; the existing event/person
        # unique key also protects against a manually restored cursor.
        FeedbackNotification.objects.bulk_create(notifications, ignore_conflicts=True)
        schedule.next_run_at = next_run
        schedule.last_run_at = now
        schedule.last_recipient_count = len(notifications)
        schedule.save(update_fields=["next_run_at", "last_run_at", "last_recipient_count"])
        return len(notifications)
