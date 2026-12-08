"""Publish platform notices through the existing robot queue and delivery history."""
import html
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .dingtalk.messages import robot_config
from .models import NotificationRecipient, PlatformNotification, RobotMessageBatch, RobotMessageDelivery
from .org.organization_access import OrganizationAccessError
from .robot_message_types import prepare_typed_message
from .robot_rich_text import public_origin

SOURCE_APP = "auth"
SOURCE_SERVICE = "auth-notifications"


def business_key(notice):
    return f"notification:{notice.id}:{notice.publication_revision}"


def is_notification_batch(batch):
    return batch.source_app_id == SOURCE_APP and batch.source_service == SOURCE_SERVICE


def active_notice(batch):
    if not is_notification_batch(batch):
        return None
    try:
        prefix, notice_id, revision = batch.business_key.split(":")
        notice_id = uuid.UUID(notice_id)
        revision = int(revision)
    except (ValueError, TypeError, AttributeError):
        return None
    if prefix != "notification":
        return None
    return PlatformNotification.objects.filter(
        pk=notice_id, publication_revision=revision, status=PlatformNotification.STATUS_PUBLISHED,
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).first()


def recipient_is_valid(batch, delivery):
    notice = active_notice(batch)
    return bool(notice and delivery.kind == "person" and NotificationRecipient.objects.filter(
        notification=notice, user_id=delivery.target_id,
    ).exists())


def queue_publication(notice, request):
    # Notice publication, its recipient snapshot and all batches commit together.
    # The worker only runs after the outer publication transaction commits.
    from .robot_messages import MAX_TARGETS, enqueue_batch

    key = business_key(notice)
    if RobotMessageBatch.objects.filter(source_app_id=SOURCE_APP, source_service=SOURCE_SERVICE, business_key=key).exists():
        return  # A repeated publish or resume of the same revision never resends.
    recipients = list(notice.recipients.order_by("user_id"))
    robot, configured = robot_config()
    failure = None
    rich = None
    publisher = getattr(request, "auth_employee", None)
    actor = getattr(request, "auth_actor_employee", None)
    identity = {
        "source_app_id": SOURCE_APP, "source_service": SOURCE_SERVICE, "business_key": key,
        "effective_user_id": request.auth_user_id,
        "effective_name": getattr(publisher, "name", "") or request.auth_user_id,
        "actor_user_id": getattr(request, "auth_actor_user_id", "") or request.auth_user_id,
        "actor_name": getattr(actor, "name", "") or getattr(publisher, "name", ""),
    }
    try:
        if not configured:
            raise OrganizationAccessError("尚未配置钉钉机器人凭据", code="ROBOT_NOT_CONFIGURED")
        try:
            origin = public_origin()
        except OrganizationAccessError:
            raise OrganizationAccessError("通知入口地址尚未配置", code="NOTIFICATION_ORIGIN_MISSING") from None
        heading = "【通知】你有一条新的通知"
        published = timezone.localtime(notice.published_at, ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")
        fields = [f"标题：{notice.title}", f"分类：{notice.category.name}",
                  f"发布人：{identity['effective_name']}", f"发布时间：{published}"]
        if notice.expires_at:
            expires = timezone.localtime(notice.expires_at - timedelta(microseconds=1), ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
            fields.append(f"到期日期：{expires}")
        rich = prepare_typed_message({
            "type": "actionCard", "title": heading,
            "contentHtml": f"<h3>{html.escape(heading)}</h3>" + "".join(f"<p>{html.escape(value)}</p>" for value in fields),
            "buttons": [{"title": "查看通知", "url": f"{origin}/?noticeId={notice.id}"}],
        }, identity)
    except OrganizationAccessError as error:
        failure = {"status": "failed", "message": str(error), "error_code": error.code, "completed_at": timezone.now()}
    for offset in range(0, len(recipients), MAX_TARGETS):
        batch = RobotMessageBatch.objects.create(
            request_id=uuid.uuid5(uuid.NAMESPACE_URL, f"maijie:{key}:batch:{offset // MAX_TARGETS}"),
            robot_code=robot, **identity,
            content=rich["plain"] if rich else notice.title,
            content_html=rich["html"] if rich else "",
            message_key=rich["key"] if rich else "sampleText",
            message_spec=rich["spec"] if rich else {}, message_param=rich["params"] if rich else {},
        )
        RobotMessageDelivery.objects.bulk_create([
            RobotMessageDelivery(batch=batch, kind="person", target_id=item.user_id, target_name=item.name, **(failure or {}))
            for item in recipients[offset:offset + MAX_TARGETS]
        ])
        if not failure:
            transaction.on_commit(lambda batch_id=batch.id: enqueue_batch(batch_id))


def delivery_summary(notice):
    deliveries = RobotMessageDelivery.objects.filter(
        batch__source_app_id=SOURCE_APP, batch__source_service=SOURCE_SERVICE, batch__business_key=business_key(notice),
    )
    counts = dict(deliveries.values("status").annotate(total=Count("id")).values_list("status", "total"))
    return {"total": sum(counts.values()), "pending": counts.get("pending", 0) + counts.get("sending", 0),
            "accepted": counts.get("accepted", 0), "failed": counts.get("failed", 0), "unknown": counts.get("unknown", 0),
            "errors": list(deliveries.filter(status__in=["failed", "unknown"]).exclude(message="").order_by("message").values_list("message", flat=True).distinct()[:5])}
