"""App-scoped suggestions. App IDs select a list, not an authorization boundary."""
from datetime import date, datetime, time, timedelta
from html import escape
import json
import math
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import F, Q, OuterRef, Subquery
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import views
from .models import (FeedbackAttachment, FeedbackItem, FeedbackProcessRecord,
                     SoftwareSuggestion, SoftwareSuggestionAttachment, SoftwareSuggestionComment,
                     SoftwareSuggestionCounter, SoftwareSuggestionFollow)

STATES = {
    "discussion": "待讨论", "review": "已转任务", "processing": "处理中",
    "completed": "完成待确认", "archived": "已完成", "pending_abort": "放弃待确认",
    "aborted": "终止放弃", "unavailable": "关联任务已移除",
}


def _state(item):
    if item.converted_at:
        if not item.task_id or item.task.deleted_at:
            return "unavailable"
        return views._feedback_workflow_state(item.task)
    return "discussion"


def _html(text):
    return "<p>" + escape(text).replace("\n", "<br>") + "</p>"


def _can_edit(request, item):
    user_id, _name = views._request_identity(request)
    return user_id == item.creator_user_id or views._request_can_manage_app(request)


def _query(app_id, user_id=""):
    follows = SoftwareSuggestionFollow.objects.filter(suggestion=OuterRef("pk"), user_id=user_id)
    return SoftwareSuggestion.objects.select_related("task").filter(app_id=app_id, deleted_at__isnull=True).annotate(
        follow_read_version=Subquery(follows.values("read_version")[:1]),
        follow_task_read_at=Subquery(follows.values("task_read_at")[:1]),
    )


def _unread_filter():
    return Q(follow_read_version__isnull=False) & (
        Q(activity_version__gt=F("follow_read_version"))
        | Q(task__updated_at__gt=F("follow_task_read_at"))
        | Q(task__isnull=False, follow_task_read_at__isnull=True)
    )


def _follow_snapshot(request, item):
    if hasattr(item, "follow_read_version"):
        return item.follow_read_version, item.follow_task_read_at
    user_id, _ = views._request_identity(request)
    row = item.follows.filter(user_id=user_id).first()
    return (row.read_version, row.task_read_at) if row else (None, None)


def _attachment_data(app_id, attachment, editable=False):
    url = f"/api/feedback/apps/{app_id}/suggestion-attachments/{attachment.pk}/content"
    return {"id": attachment.pk, "attachmentType": "video", "originalName": attachment.original_name,
            "mimeType": attachment.mime_type, "size": attachment.size, "url": url,
            "downloadUrl": url + "?download=1", "canDelete": editable}


def _serialize(request, item, *, detail=False):
    state = _state(item)
    can_edit = _can_edit(request, item) and not item.converted_at
    read_version, task_read_at = _follow_snapshot(request, item)
    unread = read_version is not None and (read_version < item.activity_version or (
        item.task_id and (task_read_at is None or task_read_at < item.task.updated_at)))
    data = {
        "id": item.pk, "appId": item.app_id, "number": item.number,
        "code": f"{item.app_id.upper()}-{item.number:04d}", "title": item.title,
        "detail": item.detail if detail else "", "detailHtml": (item.detail_html or _html(item.detail)) if detail else "",
        "creatorUserId": item.creator_user_id, "creatorName": item.creator_name,
        "createdAt": item.created_at.isoformat(), "updatedAt": item.updated_at.isoformat(),
        "revision": str(item.revision), "activityVersion": str(item.activity_version),
        "isFollowed": read_version is not None, "followUnread": bool(unread),
        "taskUpdatedAt": item.task.updated_at.isoformat() if item.task_id else "",
        # These describe the linked task only; suggestions have no stage field.
        "state": state, "stateLabel": STATES[state],
        "canEdit": bool(can_edit), "canConvert": bool(can_edit), "canDelete": _can_edit(request, item), "task": None,
        "commentCount": item.comments.count(), "attachmentCount": item.attachments.count(),
    }
    if item.task_id:
        data["task"] = {
            "id": item.task.pk, "url": f"/feedback/items/{item.task.pk}/",
            "assigneeName": item.task.assignee_name, "stateLabel": STATES[state],
            "expectedCompletionDate": item.task.expected_completion_date.isoformat() if item.task.expected_completion_date else "",
            "available": state != "unavailable",
        }
    if detail:
        data["attachments"] = [_attachment_data(item.app_id, a, bool(can_edit)) for a in item.attachments.all()]
        data["comments"] = [{"id": c.pk, "content": c.content, "contentHtml": c.content_html or _html(c.content),
                             "creatorName": c.creator_name, "createdAt": c.created_at.isoformat()} for c in item.comments.all()]
        data["resultText"] = ""
        if item.task_id:
            result = item.task.process_records.filter(action__in=[FeedbackProcessRecord.ACTION_COMPLETED,
                FeedbackProcessRecord.ACTION_ABORT_REQUESTED, FeedbackProcessRecord.ACTION_ABORTED_BY_CREATOR,
            ]).order_by("-created_at", "-id").first()
            data["resultText"] = (result.content_text if result else "") or item.task.workflow_status_reason
    return data


def _access(request, app_id):
    denied = views._ensure_app_access(request)
    if denied is not None:
        return denied
    try:
        views._normalize_feedback_app_id(app_id, required=True)
    except ValueError as exc:
        return views._error(str(exc), status=400, code="INVALID_APP_ID")
    return None


def _fields(payload):
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 200:
        raise ValueError("请填写建议标题，最多 200 个字符")
    raw = payload.get("detailHtml")
    if raw is None:
        legacy = payload.get("detail")
        if not isinstance(legacy, str):
            raise ValueError("请填写建议说明")
        raw = _html(legacy)
    if not isinstance(raw, str):
        raise ValueError("建议说明格式无效")
    html, text = views._sanitize_rich_text_html(raw, field_label="建议说明", allow_empty=False)
    if len(text) > 20000:
        raise ValueError("建议说明最多 20000 个字符")
    if "status" in payload or "stage" in payload:
        raise ValueError("建议不设置阶段")
    return {"title": title.strip(), "detail": text, "detail_html": html}


def _conflict(item, payload):
    if str(payload.get("revision", "")) != str(item.revision):
        return views._error("建议已被更新，请重新加载后核对内容", status=409, code="SUGGESTION_REVISION_CONFLICT")
    return None


def _mark_actor(request, item):
    user_id, _ = views._request_identity(request)
    SoftwareSuggestionFollow.objects.update_or_create(suggestion=item, user_id=user_id, defaults={
        "read_version": item.activity_version, "task_read_at": item.task.updated_at if item.task_id else None,
    })
    # An annotated read snapshot must not be reused after a write.
    for attr in ("follow_read_version", "follow_task_read_at"):
        if hasattr(item, attr):
            delattr(item, attr)


def _touch(request, item, *, content=False):
    item.activity_version += 1
    if content:
        item.revision += 1
    item.save()
    _mark_actor(request, item)


def _filtered(request, app_id):
    user_id, _ = views._request_identity(request)
    items = _query(app_id, user_id)
    keyword = str(request.GET.get("keyword", "")).strip()
    creator = str(request.GET.get("creator", "")).strip()
    scope = request.GET.get("view", "all")
    if scope not in ("all", "mine", "following", "unread") or max(len(keyword), len(creator)) > 200:
        raise ValueError("搜索条件无效")
    if keyword:
        items = items.filter(Q(title__icontains=keyword) | Q(detail__icontains=keyword) | Q(creator_name__icontains=keyword))
    if creator:
        items = items.filter(creator_name__icontains=creator)
    if scope == "mine":
        items = items.filter(creator_user_id=user_id)
    elif scope == "following":
        items = items.filter(follow_read_version__isnull=False)
    elif scope == "unread":
        items = items.filter(_unread_filter())
    for field, lookup, offset in (("from", "created_at__gte", 0), ("to", "created_at__lt", 1)):
        value = request.GET.get(field)
        if value:
            try:
                day = date.fromisoformat(value) + timedelta(days=offset)
            except (ValueError, TypeError, OverflowError):
                raise ValueError("提出日期无效")
            items = items.filter(**{lookup: datetime.combine(day, time.min, tzinfo=ZoneInfo("Asia/Shanghai"))})
    return items


@csrf_exempt
@require_http_methods(["GET", "POST"])
def suggestions(request, app_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    if request.method == "POST":
        payload = views._body(request)
        if payload is None:
            return views._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        try:
            fields = _fields(payload)
        except ValueError as exc:
            return views._error(str(exc), status=400, code="INVALID_SUGGESTION")
        user_id, name = views._request_identity(request)
        with transaction.atomic():
            SoftwareSuggestionCounter.objects.get_or_create(app_id=app_id)
            counter = SoftwareSuggestionCounter.objects.select_for_update().get(pk=app_id)
            item = SoftwareSuggestion.objects.create(app_id=app_id, number=counter.next_number,
                                                      creator_user_id=user_id, creator_name=name, **fields)
            counter.next_number += 1
            counter.save(update_fields=["next_number"])
            _mark_actor(request, item)
        return JsonResponse({"item": _serialize(request, item, detail=True)}, status=201)
    try:
        page = int(request.GET.get("page", 1))
        if not 1 <= page <= 100000:
            raise ValueError("页码无效")
        items = _filtered(request, app_id).prefetch_related("attachments", "comments")
    except (TypeError, ValueError) as exc:
        return views._error(str(exc), status=400, code="INVALID_QUERY")
    total = items.count()
    pages = max(1, math.ceil(total / 20))
    page = min(page, pages)
    user_id, _ = views._request_identity(request)
    unread = _query(app_id, user_id).filter(_unread_filter()).count()
    return JsonResponse({"items": [_serialize(request, item) for item in items[(page - 1) * 20:page * 20]],
                         "total": total, "page": page, "totalPages": pages, "unreadCount": unread})


@require_GET
def suggestion_summary(request, app_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    user_id, _ = views._request_identity(request)
    unread = _query(app_id, user_id).filter(_unread_filter()).order_by("-updated_at", "-id")
    return JsonResponse({"unreadCount": unread.count(), "items": [
        {"id": item.pk, "title": item.title, "code": f"{app_id.upper()}-{item.number:04d}",
         "activityVersion": str(item.activity_version), "taskUpdatedAt": item.task.updated_at.isoformat() if item.task_id else ""}
        for item in unread[:5]]})


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def suggestion(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    user_id, _ = views._request_identity(request)
    with transaction.atomic():
        if request.method == "DELETE":
            # Include the tombstone only for authorized, idempotent deletion retries.
            item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id).first()
            if item is None:
                return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
            if not _can_edit(request, item):
                return views._error("只有提出人或管理员可以删除建议", status=403, code="SUGGESTION_DELETE_DENIED")
            if item.deleted_at:
                return JsonResponse({"ok": True, "deleted": True, "id": item.pk})
            payload = views._body(request)
            if payload is None:
                return views._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
            conflict = _conflict(item, payload)
            if conflict is not None:
                return conflict
            item.deleted_at = timezone.now()
            item.deleted_by_user_id, item.deleted_by_name = views._request_identity(request)
            item.deleted_actor_user_id = str(getattr(request, "auth_actor_user_id", "") or item.deleted_by_user_id)[:64]
            item.deleted_actor_name = str(getattr(request, "auth_actor_name", "") or item.deleted_by_name)[:128]
            item.revision += 1
            item.save(update_fields=["deleted_at", "deleted_by_user_id", "deleted_by_name", "deleted_actor_user_id",
                                     "deleted_actor_name", "revision", "updated_at"])
            return JsonResponse({"ok": True, "deleted": True, "id": item.pk})
        query = _query(app_id, user_id)
        if request.method == "PATCH":
            query = query.select_related(None).select_for_update()
        item = query.filter(pk=suggestion_id).first()
        if item is None:
            return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
        if request.method == "PATCH":
            denied = _write_denied(request, item)
            if denied is not None:
                return denied
            payload = views._body(request)
            if payload is None:
                return views._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
            conflict = _conflict(item, payload)
            if conflict is not None:
                return conflict
            try:
                fields = _fields(payload)
            except ValueError as exc:
                return views._error(str(exc), status=400, code="INVALID_SUGGESTION")
            for name, value in fields.items():
                setattr(item, name, value)
            _touch(request, item, content=True)
        return JsonResponse({"item": _serialize(request, item, detail=True)})


def _write_denied(request, item):
    if not _can_edit(request, item) or item.converted_at:
        return views._error("只有提出人或管理员可以修改未转任务的建议", status=403, code="SUGGESTION_EDIT_DENIED")
    return None


@csrf_exempt
@require_POST
def suggestion_comment(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    payload = views._body(request)
    raw = payload.get("contentHtml") if payload else None
    if raw is None and payload and isinstance(payload.get("content"), str):
        raw = _html(payload["content"])
    try:
        if not isinstance(raw, str):
            raise ValueError("请填写讨论意见")
        html, text = views._sanitize_rich_text_html(raw, field_label="讨论意见", allow_empty=False)
        if len(text) > 5000:
            raise ValueError("讨论意见最多 5000 个字符")
    except ValueError as exc:
        return views._error(str(exc), status=400, code="INVALID_COMMENT")
    with transaction.atomic():
        item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id, deleted_at__isnull=True).first()
        if item is None:
            return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
        user_id, name = views._request_identity(request)
        SoftwareSuggestionComment.objects.create(suggestion=item, content=text, content_html=html,
                                                 creator_user_id=user_id, creator_name=name)
        _touch(request, item)
        return JsonResponse({"item": _serialize(request, item, detail=True)}, status=201)


@csrf_exempt
@require_POST
def suggestion_follow(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    payload = views._body(request)
    if not payload or not isinstance(payload.get("follow"), bool):
        return views._error("关注参数无效", status=400, code="INVALID_FOLLOW")
    with transaction.atomic():
        item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id, deleted_at__isnull=True).first()
        if item is None:
            return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
        user_id, _ = views._request_identity(request)
        if payload["follow"]:
            # Following subscribes from the current version, without inventing unread history.
            SoftwareSuggestionFollow.objects.get_or_create(suggestion=item, user_id=user_id, defaults={
                "read_version": item.activity_version, "task_read_at": item.task.updated_at if item.task_id else None})
        else:
            item.follows.filter(user_id=user_id).delete()
        return JsonResponse({"item": _serialize(request, item, detail=True)})


@csrf_exempt
@require_POST
def suggestion_read(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    payload = views._body(request) or {}
    try:
        version = int(payload.get("activityVersion", ""))
        task_at = parse_datetime(payload.get("taskUpdatedAt", "")) if payload.get("taskUpdatedAt") else None
        if version < 1 or payload.get("taskUpdatedAt") and task_at is None or task_at is not None and timezone.is_naive(task_at):
            raise ValueError
    except (ValueError, TypeError):
        return views._error("已读版本无效", status=400, code="INVALID_READ_VERSION")
    with transaction.atomic():
        item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id, deleted_at__isnull=True).first()
        if item is None:
            return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
        user_id, _ = views._request_identity(request)
        follow = item.follows.filter(user_id=user_id).first()
        if follow:
            if version > item.activity_version or task_at and (not item.task_id or task_at > item.task.updated_at):
                return views._error("已读版本已失效", status=409, code="INVALID_READ_VERSION")
            follow.read_version = max(follow.read_version, version)
            if task_at and (follow.task_read_at is None or task_at > follow.task_read_at):
                follow.task_read_at = task_at
            follow.save()
        return JsonResponse({"item": _serialize(request, item, detail=True)})


@csrf_exempt
@require_http_methods(["POST", "DELETE"])
def suggestion_attachments(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    if request.method == "POST":
        if request.POST.get("attachmentType", "video") != "video":
            return views._error("目前支持视频附件", status=400, code="ATTACHMENT_TYPE_NOT_ALLOWED")
        upload = request.FILES.get("file")
        if upload is None:
            return views._error("请选择视频附件", status=400, code="MISSING_ATTACHMENT")
        original_name, mime, failure = views._validate_video_attachment_upload(upload)
        if failure is not None:
            return failure
        payload = request.POST
    else:
        payload = views._body(request) or {}
    new_file = None
    try:
        with transaction.atomic():
            item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id, deleted_at__isnull=True).first()
            if item is None:
                return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
            denied = _write_denied(request, item)
            if denied is not None:
                return denied
            conflict = _conflict(item, payload)
            if conflict is not None:
                return conflict
            old = list(item.attachments.all())
            if request.method == "POST":
                user_id, _ = views._request_identity(request)
                attachment = SoftwareSuggestionAttachment(suggestion=item, original_name=original_name,
                    mime_type=mime, size=upload.size, uploaded_by=user_id,
                    uploaded_actor_id=str(getattr(request, "auth_actor_user_id", "") or user_id)[:64])
                attachment.file.save(original_name, upload, save=False)
                new_file = attachment.file
            for attachment_old in old:
                stored = attachment_old.file
                attachment_old.delete()
                transaction.on_commit(lambda f=stored: views._delete_feedback_stored_file(f.storage, f.name))
            if request.method == "POST":
                attachment.save(force_insert=True)
            _touch(request, item, content=True)
            data = _serialize(request, item, detail=True)
        new_file = None
        return JsonResponse({"item": data}, status=201 if request.method == "POST" else 200)
    except Exception:
        if new_file:
            views._delete_feedback_stored_file(new_file.storage, new_file.name)
        return views._error("附件保存失败，请重试", status=500, code="ATTACHMENT_SAVE_FAILED")


@require_GET
def suggestion_attachment_content(request, app_id, attachment_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    attachment = SoftwareSuggestionAttachment.objects.filter(pk=attachment_id, suggestion__app_id=app_id,
                                                             suggestion__deleted_at__isnull=True).first()
    if attachment is None:
        return views._error("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND")
    try:
        handle = attachment.file.open("rb")
    except (OSError, ValueError):
        return views._error("附件文件不存在", status=404, code="ATTACHMENT_FILE_NOT_FOUND")
    response = FileResponse(handle, as_attachment=request.GET.get("download") == "1",
                            filename=attachment.original_name, content_type=attachment.mime_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@csrf_exempt
@require_POST
def suggestion_convert(request, app_id, suggestion_id):
    denied = _access(request, app_id)
    if denied is not None:
        return denied
    payload = views._body(request)
    if payload is None:
        return views._error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    copied_file = None
    try:
        with transaction.atomic():
            item = SoftwareSuggestion.objects.select_for_update().filter(app_id=app_id, pk=suggestion_id, deleted_at__isnull=True).first()
            if item is None:
                return views._error("建议不存在", status=404, code="SUGGESTION_NOT_FOUND")
            if not _can_edit(request, item):
                return views._error("只有提出人或管理员可以转为任务", status=403, code="SUGGESTION_CONVERT_DENIED")
            if item.converted_at:
                return JsonResponse({"created": False, "item": _serialize(request, item, detail=True)})
            conflict = _conflict(item, payload)
            if conflict is not None:
                return conflict
            detail_html = item.detail_html or _html(item.detail)
            detail_html += f"<p>来源建议：{escape(item.app_id.upper())}-{item.number:04d}，提出人：{escape(item.creator_name)}</p>"
            comments = list(item.comments.all())
            if comments:
                detail_html += "<h3>讨论记录</h3>" + "".join(
                    f"<p>{escape(c.creator_name)}：</p>" + (c.content_html or _html(c.content)) for c in comments)
            response = views._create_feedback_from_payload(
                request,
                {
                    "title": item.title, "detailHtml": detail_html, "appId": app_id,
                    "sourceId": f"software-suggestion:{item.pk}", "assigneeUserId": payload.get("assigneeUserId"),
                    "expectedCompletionDate": payload.get("expectedCompletionDate", ""), "orgRevision": payload.get("orgRevision"),
                },
                require_category=False,
            )
            if response.status_code != 201:
                return response
            item.task = FeedbackItem.objects.get(pk=json.loads(response.content)["item"]["id"])
            for source in item.attachments.all():
                attachment = FeedbackAttachment(item=item.task, attachment_type="video", original_name=source.original_name,
                    mime_type=source.mime_type, size=source.size, uploaded_by=source.uploaded_by,
                    uploaded_actor_id=source.uploaded_actor_id)
                with source.file.open("rb") as handle:
                    attachment.file.save(source.original_name, handle, save=False)
                copied_file = attachment.file
                attachment.save(force_insert=True)
            item.converted_at = timezone.now()
            _touch(request, item, content=True)
            data = _serialize(request, item, detail=True)
        copied_file = None
        return JsonResponse({"created": True, "item": data}, status=201)
    except Exception:
        if copied_file:
            views._delete_feedback_stored_file(copied_file.storage, copied_file.name)
        return views._error("转任务失败，请重试；建议和附件仍保留", status=500, code="SUGGESTION_CONVERT_FAILED")
