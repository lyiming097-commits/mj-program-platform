"""Task events -> durable per-person DingTalk action cards.

Enqueue only inside the business transaction. The separate dispatcher never
changes the saved UUID, content or recipient when reconciling an uncertain send.
"""
from datetime import timedelta
from html import escape
import logging
import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageClient, RobotMessageError

from .models import FeedbackFollow, FeedbackNotification, FeedbackProcessRecord

logger = logging.getLogger(__name__)
ACTIVE_STATUSES = ("pending", "checking", "sending")
TERMINAL_STATUSES = ("accepted", "failed", "partial", "unknown")
SILENT_ACTIONS = frozenset({"archived", "abort_approved", "update", "delete", "restore", "purge"})
ACTION_LABELS = dict(FeedbackProcessRecord.ACTION_CHOICES) | {
    "update": "修改任务", "delete": "删除任务", "restore": "恢复任务",
    "purge": "彻底删除任务", "attachment_added": "上传附件",
    "attachment_replaced": "替换附件", "attachment_deleted": "删除附件",
}


def _plain(value, limit=700):
    # Titles/buttons reject control characters; only plain text enters cards.
    value = " ".join(str(value or "").split())
    value = "".join(char for char in value if char.isprintable())
    return value if len(value) <= limit else value[:limit - 1] + "…"


def _primary_recipients(item, action):
    if action == "intervention_requested":
        return {item.intervention_user_id} - {""}
    if action == "intervention_continued":
        return {item.assignee_user_id} - {""}
    if action == "intervention_abandoned":
        return {item.creator_user_id} - {""}
    if action in {"created", "transferred", "returned", "abort_rejected", "aborted_by_creator"}:
        return {item.assignee_user_id} - {""}
    if action in {"accepted", "completed", "abort_requested"}:
        return {item.creator_user_id} - {""}
    return {item.creator_user_id, item.assignee_user_id} - {""}


def _notification_card(item, *, action, actor_name, user_id, primary_recipients, previous_assignee_name):
    actor = _plain(actor_name, 128) or "操作人"
    if user_id not in primary_recipients:
        heading, second_line = "你关注的任务有新动态", f"操作：{actor} · {ACTION_LABELS[action]}"
    elif action == "created":
        heading = "你有一条新的任务"
        second_line = f"发起人：{_plain(item.creator_name or item.creator_user_id, 128)}"
    elif action == "transferred":
        # If the new assignee is also the creator/follower, the actionable
        # assignment takes precedence; they still receive only one card.
        if user_id == item.assignee_user_id:
            heading, second_line = "你有一条转交的任务", f"转交人：{actor}"
        else:
            heading = "你发起的任务已转交"
            previous = _plain(previous_assignee_name, 128) or "原负责人"
            current = _plain(item.assignee_name or item.assignee_user_id, 128)
            second_line = f"负责人：{previous} → {current}"
    else:
        template = {
            "intervention_requested": ("你有一条任务待介入", "申请人"),
            "intervention_continued": ("你的任务获得支持继续", "评价人"),
            "intervention_abandoned": ("你有一条放弃申请待确认", "评价人"),
            "accepted": ("你发起的任务已接受", "接收人"),
            "completed": ("你有一条任务待确认完成", "提交人"),
            "abort_requested": ("你有一条放弃申请待确认", "申请人"),
            "returned": ("你的任务被退回处理", "退回人"),
            "abort_rejected": ("你的放弃申请未通过", "确认人"),
            "archived": ("你的任务已确认完成", "确认人"),
            "abort_approved": ("你的任务已终止", "操作人"),
            "aborted_by_creator": ("你的任务已终止", "操作人"),
        }.get(action)
        if template:
            heading, actor_label = template
            second_line = f"{actor_label}：{actor}"
        else:
            heading, second_line = "你的任务有新动态", f"操作：{actor} · {ACTION_LABELS[action]}"
    title = f"【我要提议】{heading}"
    lines = [f"标题：{_plain(item.title, 200)}", second_line]
    return {
        "type": "actionCard",
        "title": title,
        # DingTalk uses `title` for the conversation preview. Include a heading
        # in the body too, followed by exactly two lines of event information.
        "contentHtml": f"<h3>{escape(title)}</h3>" + "".join(f"<p>{escape(line)}</p>" for line in lines),
        "buttons": [{
            "title": "查看详情",
            "url": settings.FEEDBACK_PORTAL_URL.rstrip("/") + "/?" + urlencode({"app": "feedback", "itemId": item.pk}),
        }],
    }


def enqueue_notification(item, *, event_key, action, actor_name, previous_assignee_name=""):
    if not connection.in_atomic_block:
        raise RuntimeError("Task notifications must be saved in the business transaction")
    if action in SILENT_ACTIONS:
        return
    primary_recipients = _primary_recipients(item, action)
    recipients = set(primary_recipients)
    # Transfers only notify the new assignee, even when other roles follow.
    if action != "transferred":
        recipients.update(FeedbackFollow.objects.filter(item=item).values_list("user_id", flat=True))
    recipients.discard("")
    # One recipient per delivery isolates unavailable accounts and has no
    # 100-person limit; overlapping roles receive exactly one card per event.
    for user_id in sorted(recipients):
        message = _notification_card(
            item, action=action, actor_name=actor_name, user_id=user_id,
            primary_recipients=primary_recipients, previous_assignee_name=previous_assignee_name,
        )
        FeedbackNotification.objects.get_or_create(
            event_key=event_key, user_id=user_id,
            defaults={"item_id": item.pk, "action": action, "message": message},
        )


def enqueue_process_notification(item, record, *, previous_assignee_name=""):
    enqueue_notification(
        item, event_key=f"process:{record.pk}", action=record.action,
        actor_name=record.actor_name or record.actor_user_id,
        previous_assignee_name=previous_assignee_name,
    )


def _claim():
    now = timezone.now()
    with transaction.atomic():
        rows = FeedbackNotification.objects.filter(
            status__in=ACTIVE_STATUSES, next_attempt_at__lte=now,
        ).filter(Q(lease_until__isnull=True) | Q(lease_until__lte=now))
        rows = rows.select_for_update(skip_locked=True) if connection.features.has_select_for_update_skip_locked else rows.select_for_update()
        row = rows.order_by("id").first()
        if row is None:
            return None
        row.lease_token = uuid.uuid4()
        row.lease_until = now + timedelta(minutes=2)
        row.attempts += 1
        row.status = "checking"
        row.save(update_fields=["lease_token", "lease_until", "attempts", "status", "updated_at"])
        return row


def dispatch_one(client=None):
    row = _claim()
    if row is None:
        return False
    client = client or RobotMessageClient(timeout=15)
    result, status, error_code = {}, "checking", ""
    try:
        # Retry and crash recovery always look up the original request first.
        if row.attempts > 1:
            try:
                result = client.get(str(row.message_request_id))
            except RobotMessageError as error:
                if error.status_code != 404:
                    raise
        if not result:
            from .task_reminders import delivery_current
            if not delivery_current(row):
                FeedbackNotification.objects.filter(pk=row.pk, lease_token=row.lease_token).update(
                    status="cancelled", lease_until=None, lease_token=None, updated_at=timezone.now())
                return True
            result = client.send(
                message_request_id=str(row.message_request_id),
                message=row.message, user_ids=[row.user_id],
                business_key=(f"feedback:{row.item_id}:{row.event_key}" if row.item_id is not None else f"feedback:{row.event_key}"),
            )
        remote_status = result.get("status")
        if remote_status in TERMINAL_STATUSES:
            status = remote_status
        elif remote_status in {"pending", "sending"}:
            status = "sending"
        else:
            error_code = "INVALID_ROBOT_STATUS"
    except RobotMessageError as error:
        error_code = error.code
        if not error.uncertain and error.status_code < 500 and error.status_code not in {408, 429}:
            status = "failed"
    except (OSError, ValueError):
        # No blind resend: even a malformed response goes through reconciliation.
        error_code = "ROBOT_RESULT_UNCERTAIN"
    delay = min(300, 5 * 2 ** min(row.attempts - 1, 6))
    FeedbackNotification.objects.filter(pk=row.pk, lease_token=row.lease_token).update(
        status=status, result=result, error_code=error_code,
        next_attempt_at=timezone.now() + timedelta(seconds=delay),
        lease_until=None, lease_token=None, updated_at=timezone.now(),
    )
    if status in {"failed", "partial", "unknown"} or error_code:
        logger.warning("Task notification %s status=%s code=%s", row.pk, status, error_code)
    return True
