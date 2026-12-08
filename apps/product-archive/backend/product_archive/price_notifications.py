"""Committed price handoffs -> per-person DingTalk reminders through Auth."""
from datetime import timedelta
from html import escape
import logging
import os
import uuid
from urllib.parse import urlencode

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from platform_auth.robot_messages import RobotMessageClient, RobotMessageError

from .models import ProductArchivePriceNotification, ProductArchivePriceWorkflowSettings
from .price_workflow_scopes import configured_scopes, resolve_members

logger = logging.getLogger(__name__)
ACTIVE_STATUSES = ("pending", "checking", "sending")
TERMINAL_STATUSES = ("accepted", "failed", "partial", "unknown")
STAGE_LABELS = {"validation": "价格校验", "approval": "价格审核"}


def enqueue_stage_notification(request, stage, product_count):
    if not connection.in_atomic_block:
        raise RuntimeError("Price reminders must be saved inside the handoff transaction")
    if stage not in STAGE_LABELS:
        raise ValueError("Unsupported price notification stage")
    if not product_count:
        return
    # Snapshot all configured recipients at submission time, including the
    # submitter when they also own the next stage. No implicit admin broadcast.
    config = ProductArchivePriceWorkflowSettings.objects.filter(pk=1).first()
    recipients = sorted({row["id"] for row in resolve_members(request, configured_scopes(config, stage))})
    if not recipients:
        return
    actor = " ".join(str(getattr(request, "auth_user_name", "") or "价格流程负责人").split())[:128]
    label = STAGE_LABELS[stage]
    title = f"【产品档案】有新的{label}待处理"
    public_url = os.getenv("PRODUCT_ARCHIVE_PUBLIC_URL", "https://oa.hzmaijie.com:4433/product-archive/").rstrip("/")
    message = {
        "type": "actionCard", "title": title,
        "contentHtml": f"<h3>{escape(title)}</h3><p>提交人：{escape(actor)}</p>"
                       f"<p>本批次：{product_count} 个产品</p><p>请进入{label}，核对并处理最新内容。</p>",
        "buttons": [{"title": f"查看{label}", "url": public_url + "/?" + urlencode({"priceStage": stage})}],
    }
    _enqueue(stage, recipients, message)


def enqueue_release_notification(request, product_count, version_count):
    if not connection.in_atomic_block:
        raise RuntimeError("Price release reminders must be saved inside the publish transaction")
    if not product_count:
        return
    config = ProductArchivePriceWorkflowSettings.objects.filter(pk=1).first()
    recipients = sorted({row["id"] for row in resolve_members(request, configured_scopes(config, "release"))})
    if not recipients:
        return
    actor = " ".join(str(getattr(request, "auth_user_name", "") or "价格审核负责人").split())[:128]
    title = "【产品档案】价格版本已发布"
    public_url = os.getenv("PRODUCT_ARCHIVE_PUBLIC_URL", "https://oa.hzmaijie.com:4433/product-archive/").rstrip("/")
    message = {
        "type": "actionCard", "title": title,
        "contentHtml": f"<h3>{escape(title)}</h3><p>发版人：{escape(actor)}</p>"
                       f"<p>本批次：{product_count} 个产品，{version_count} 个版本</p>"
                       "<p>正式价格已生效，可进入产品档案的历史版本查看。</p>",
        "buttons": [{"title": "打开产品档案", "url": public_url + "/?" + urlencode({"priceStage": "approval"})}],
    }
    _enqueue("release", recipients, message)


def _enqueue(stage, recipients, message):
    event_id = uuid.uuid4()
    # A disabled recipient cannot prevent the remaining owners being notified.
    ProductArchivePriceNotification.objects.bulk_create([
        ProductArchivePriceNotification(event_id=event_id, stage=stage, user_id=user_id,
                                        message=message, next_attempt_at=timezone.now())
        for user_id in recipients
    ])


def _claim():
    now = timezone.now()
    with transaction.atomic():
        rows = ProductArchivePriceNotification.objects.filter(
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
        # A timeout or crash never generates another UUID/payload. Query first;
        # only a confirmed missing request permits resending the original one.
        if row.attempts > 1:
            try:
                result = client.get(str(row.message_request_id))
            except RobotMessageError as error:
                if error.status_code != 404:
                    raise
        if not result:
            result = client.send(message_request_id=str(row.message_request_id), message=row.message,
                                 user_ids=[row.user_id], business_key=f"product-archive:price:{row.stage}:{row.event_id}")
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
        error_code = "ROBOT_RESULT_UNCERTAIN"
    delay = min(300, 5 * 2 ** min(row.attempts - 1, 6))
    ProductArchivePriceNotification.objects.filter(pk=row.pk, lease_token=row.lease_token).update(
        status=status, result=result, error_code=error_code,
        next_attempt_at=timezone.now() + timedelta(seconds=delay),
        lease_until=None, lease_token=None, updated_at=timezone.now(),
    )
    if status in {"failed", "partial", "unknown"} or error_code:
        logger.warning("Price notification %s status=%s code=%s", row.pk, status, error_code)
    return True
