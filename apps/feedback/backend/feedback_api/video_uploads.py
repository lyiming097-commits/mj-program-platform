"""Private video staging, attachment binding and bounded expiry cleanup."""
from datetime import timedelta
import uuid

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from .models import FeedbackAttachment, FeedbackItem, FeedbackVideoUpload
from .notifications import enqueue_notification
from .views import (
    _body, _delete_feedback_stored_file, _ensure_app_access, _error,
    _feedback_write_denied, _request_can_manage_app, _request_identity,
    _serialize_feedback_attachment, _validate_video_attachment_upload,
    MAX_VIDEO_ATTACHMENT_SIZE,
)


def _owner(request):
    user_id = _request_identity(request)[0]
    actor_id = str(getattr(request, "auth_actor_user_id", "") or user_id).strip()
    return {"uploaded_by": user_id, "uploaded_actor_id": actor_id}


@csrf_exempt
@require_POST
def video_uploads(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    files = [file for key in request.FILES for file in request.FILES.getlist(key)]
    if len(files) != 1:
        return _error("请选择一个视频文件", status=400, code="ATTACHMENT_FILE_REQUIRED")
    file = files[0]
    name, mime, failure = _validate_video_attachment_upload(file, max_size=MAX_VIDEO_ATTACHMENT_SIZE)
    if failure is not None:
        return failure
    upload = FeedbackVideoUpload(
        original_name=name, mime_type=mime, size=file.size,
        expires_at=timezone.now() + timedelta(hours=24), **_owner(request),
    )
    try:
        upload.file.save(name, file, save=False)
        upload.save(force_insert=True)
    except Exception:
        if upload.file.name:
            _delete_feedback_stored_file(upload.file.storage, upload.file.name)
        return _error("视频上传失败，请重试", status=500, code="ATTACHMENT_SAVE_FAILED")
    return JsonResponse({"uploadId": str(upload.pk), "expiresAt": upload.expires_at.isoformat()}, status=201)


@csrf_exempt
@require_http_methods(["DELETE"])
def video_upload(request, upload_id):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    with transaction.atomic():
        upload = FeedbackVideoUpload.objects.select_for_update().filter(pk=upload_id, **_owner(request)).first()
        if upload is None:
            return _error("临时视频不存在", status=404, code="VIDEO_UPLOAD_NOT_FOUND")
        # A late cancel must never delete the file now owned by a saved item.
        if upload.consumed_at is None:
            try:
                upload.file.storage.delete(upload.file.name)
            except Exception:
                return _error("临时视频清理失败", status=503, code="VIDEO_UPLOAD_CLEANUP_FAILED")
            upload.delete()
    return JsonResponse({"ok": True})


def bind_video_upload(request, item_id):
    payload = _body(request)
    try:
        upload_id = uuid.UUID(str((payload or {}).get("uploadId", "")))
    except (ValueError, TypeError, AttributeError):
        return _error("请选择并上传视频", status=400, code="INVALID_VIDEO_UPLOAD")
    with transaction.atomic():
        item = FeedbackItem.objects.select_for_update().filter(pk=item_id, deleted_at__isnull=True).first()
        if item is None:
            return _error("提议记录不存在或已删除", status=404, code="ITEM_NOT_FOUND")
        denied = _feedback_write_denied(request, item)
        if denied is not None:
            return denied
        upload = FeedbackVideoUpload.objects.select_for_update().filter(pk=upload_id, **_owner(request)).first()
        if upload is None:
            return _error("临时视频不存在，请重新上传", status=404, code="VIDEO_UPLOAD_NOT_FOUND")
        # Retrying a binding whose response was lost returns the same attachment.
        if upload.consumed_at is not None:
            attachment = FeedbackAttachment.objects.filter(pk=upload.attachment_id, item=item).first()
            if attachment is None:
                return _error("该视频已使用或被替换，请重新上传", status=409, code="VIDEO_UPLOAD_CONSUMED")
        else:
            if upload.expires_at <= timezone.now():
                return _error("临时视频已过期，请重新上传", status=409, code="VIDEO_UPLOAD_EXPIRED")
            if not upload.file.storage.exists(upload.file.name):
                return _error("临时视频不可用，请重新上传", status=409, code="VIDEO_UPLOAD_MISSING")
            old_attachments = list(FeedbackAttachment.objects.select_for_update().filter(item=item, attachment_type="video"))
            old_files = [(old.file.storage, old.file.name) for old in old_attachments]
            for old in old_attachments:
                old.delete()
            # Reuse the stored file: binding never recopies a 200 MB payload.
            attachment = FeedbackAttachment.objects.create(
                item=item, file=upload.file.name, original_name=upload.original_name,
                mime_type=upload.mime_type, size=upload.size,
                uploaded_by=upload.uploaded_by, uploaded_actor_id=upload.uploaded_actor_id,
            )
            upload.attachment = attachment
            upload.consumed_at = timezone.now()
            upload.save(update_fields=["attachment", "consumed_at"])
            enqueue_notification(
                item, event_key=f"attachment:{attachment.pk}:upload",
                action="attachment_replaced" if old_attachments else "attachment_added",
                actor_name=_request_identity(request)[1] or upload.uploaded_by,
            )
            for storage, name in old_files:
                transaction.on_commit(lambda storage=storage, name=name: _delete_feedback_stored_file(storage, name))
        result = _serialize_feedback_attachment(
            attachment, request_user_id=_request_identity(request)[0],
            can_manage_app=_request_can_manage_app(request),
        )
    return JsonResponse({"ok": True, "item": result}, status=201)


def cleanup_expired_video_uploads(*, limit=100):
    """Keep failed deletions retryable; lock rows against concurrent binding."""
    ids = list(FeedbackVideoUpload.objects.filter(expires_at__lte=timezone.now()).order_by("expires_at").values_list("pk", flat=True)[:limit])
    count = 0
    for upload_id in ids:
        with transaction.atomic():
            upload = FeedbackVideoUpload.objects.select_for_update().filter(pk=upload_id, expires_at__lte=timezone.now()).first()
            if upload is None:
                continue
            if upload.consumed_at is None:
                upload.file.storage.delete(upload.file.name)
            upload.delete()
            count += 1
    return count
