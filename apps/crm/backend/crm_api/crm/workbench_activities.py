"""Company and personal activities in the CRM workbench."""

from datetime import datetime
import json
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import FileResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmWorkbenchActivity, CrmWorkbenchActivityAttachment, CrmWorkbenchActivityRecord, Employee
from . import views


SHANGHAI = ZoneInfo("Asia/Shanghai")
MIB = 1024 * 1024
ATTACHMENT_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
    ".gif": "image/gif", ".pdf": "application/pdf", ".txt": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
OFFICE_PARTS = {".docx": "word/document.xml", ".xlsx": "xl/workbook.xml", ".pptx": "ppt/presentation.xml"}


class ActivityError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _scope(request):
    context = views._crm_request_context(request)
    user_id = views.get_request_permission_user_id(request)
    can_publish = views._is_crm_admin_request(request)
    can_create = can_publish or (
        views._ensure_not_limited_opportunity_role(request) is None and context["permission"] == "user"
    )
    user_ids = {*context["accessible_user_ids"], user_id}
    return user_id, can_publish, can_create, user_ids


def _activities(can_publish, user_ids):
    rows = CrmWorkbenchActivity.objects.all()
    return rows if can_publish else rows.filter(Q(scope="company") | Q(owner_user_id__in=user_ids))


def _text(data, key, label, length, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > length or (required and not value.strip()):
        raise ActivityError(f"请检查{label}（最多 {length} 字）")
    return value.strip()


def _datetime(value, label, optional=False):
    if optional and not value:
        return None
    try:
        output = datetime.strptime(value, "%Y-%m-%dT%H:%M")
        if output.isoformat(timespec="minutes") != value:
            raise ValueError
        return output.replace(tzinfo=SHANGHAI)
    except (TypeError, ValueError) as error:
        raise ActivityError(f"请填写有效的{label}") from error


def _time(value):
    return value.astimezone(SHANGHAI).isoformat(timespec="minutes")[:16] if value else ""


def _uuid(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError) as error:
        raise ActivityError("请提供有效的活动标识") from error


def _revision(data, existing):
    expected = str(existing.revision) if existing else ""
    if str(data.get("revision") or "") != expected:
        raise ActivityError("记录已更新，请刷新后重试", 409)


def _payload(request):
    if request.content_type != "multipart/form-data":
        payload = views._body(request)
    else:
        try:
            payload = json.loads(request.POST.get("payload", ""))
        except (TypeError, ValueError) as error:
            raise ActivityError("活动请求格式无效") from error
    if not isinstance(payload, dict):
        raise ActivityError("活动请求格式无效")
    return payload


def _state(user_id, can_publish, can_create, user_ids):
    records = CrmWorkbenchActivityRecord.objects.prefetch_related("attachments")
    if not can_publish:
        records = records.filter(author_user_id__in=user_ids)
    rows = list(_activities(can_publish, user_ids).prefetch_related(Prefetch("records", queryset=records)))
    people = {row.owner_user_id for row in rows}
    people.update(record.author_user_id for row in rows for record in row.records.all())
    names = dict(Employee.objects.filter(user_id__in=people).values_list("user_id", "name"))
    return {
        "actorId": user_id, "canCreate": can_create, "canPublish": can_publish,
        "activities": [{
            "id": str(row.pk), "scope": row.scope, "type": row.activity_type, "title": row.title,
            "startAt": _time(row.start_at), "endAt": _time(row.end_at), "location": row.location,
            "organizer": row.organizer, "description": row.description, "ownerName": names.get(row.owner_user_id, ""),
            "revision": str(row.revision),
            "canEdit": can_publish if row.scope == "company" else can_create and row.owner_user_id == user_id,
            "canRecord": can_create and (row.scope == "company" or row.owner_user_id == user_id),
            "records": [{
                "id": str(record.pk), "authorId": record.author_user_id, "authorName": names.get(record.author_user_id, ""),
                "revision": str(record.revision), "updatedAt": record.updated_at.isoformat(),
                "participants": record.participants, "process": record.process,
                "outcome": record.outcome, "followUp": record.follow_up,
                "attachments": [{
                    "id": str(file.pk), "name": file.name, "type": file.content_type, "size": file.size,
                } for file in record.attachments.all()],
            } for record in row.records.all()],
        } for row in rows],
    }


def _save_activity(data, user_id, can_publish, user_ids):
    scope = data.get("scope")
    retried = None
    if scope not in ("personal", "company"):
        raise ActivityError("请选择有效的活动范围")
    if scope == "company" and not can_publish:
        raise ActivityError("当前账号无权发布公司活动", 403)
    if data.get("id"):
        row = _activities(can_publish, user_ids).select_for_update().filter(pk=_uuid(data["id"])).first()
        if row is None:
            raise ActivityError("活动不存在", 404)
        if row.scope != scope or (scope == "personal" and row.owner_user_id != user_id):
            raise ActivityError("当前账号无权编辑该活动", 403)
        _revision(data, row)
        row.revision += 1
    else:
        _revision(data, None)
        activity_id = _uuid(data.get("token")) if data.get("token") else uuid4()
        retried = CrmWorkbenchActivity.objects.select_for_update().filter(pk=activity_id, owner_user_id=user_id).first()
        row = CrmWorkbenchActivity(pk=activity_id, owner_user_id=user_id, scope=scope)
    row.activity_type = _text(data, "type", "活动类型", 60, required=True)
    row.title = _text(data, "title", "活动名称", 240, required=True)
    row.start_at = _datetime(data.get("startAt"), "开始时间")
    row.end_at = _datetime(data.get("endAt"), "结束时间", optional=True)
    if row.end_at and row.end_at < row.start_at:
        raise ActivityError("结束时间不能早于开始时间")
    row.location = _text(data, "location", "活动地点", 300)
    row.organizer = _text(data, "organizer", "组织方", 240)
    row.description = _text(data, "description", "活动说明", 8000)
    if retried:
        compared = ("scope", "activity_type", "title", "start_at", "end_at", "location", "organizer", "description")
        if any(getattr(row, key) != getattr(retried, key) for key in compared):
            raise ActivityError("活动登记已更新，请重新打开后保存", 409)
        return retried.pk
    row.save(force_insert=row._state.adding)
    return row.pk


def _upload_type(upload):
    suffix = Path(upload.name).suffix.lower()
    content_type = ATTACHMENT_TYPES.get(suffix)
    if not content_type or not 1 <= upload.size <= 5 * MIB:
        raise ActivityError("附件类型无效或超过 5 MiB")
    header = upload.read(16)
    upload.seek(0)
    signatures = {
        ".jpg": (b"\xff\xd8\xff",), ".jpeg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG\r\n\x1a\n",),
        ".gif": (b"GIF87a", b"GIF89a"), ".webp": (b"RIFF",), ".pdf": (b"%PDF-",),
        ".docx": (b"PK\x03\x04",), ".xlsx": (b"PK\x03\x04",), ".pptx": (b"PK\x03\x04",),
    }
    if suffix in signatures and not header.startswith(signatures[suffix]):
        raise ActivityError("附件内容与文件类型不符")
    if suffix == ".webp" and header[8:12] != b"WEBP":
        raise ActivityError("附件内容与文件类型不符")
    if suffix in OFFICE_PARTS:
        try:
            with ZipFile(upload) as archive:
                manifest = archive.getinfo("[Content_Types].xml")
                if manifest.file_size > 256 * 1024:
                    raise ValueError
                parts = {name.lower() for name in archive.namelist()}
                if OFFICE_PARTS[suffix] not in parts or "_rels/.rels" not in parts or any(
                    "vbaproject" in part or "/activex/" in part or "/embeddings/" in part for part in parts
                ):
                    raise ValueError
                if b"macroenabled" in archive.read(manifest).lower():
                    raise ValueError
        except (BadZipFile, KeyError, ValueError) as error:
            raise ActivityError("无法识别附件的 Office 文档格式") from error
        finally:
            upload.seek(0)
    return suffix, content_type


def _save_record(request, data, user_id, can_publish, user_ids, stored):
    activity = _activities(can_publish, user_ids).select_for_update().filter(pk=_uuid(data.get("activityId"))).first()
    if activity is None:
        raise ActivityError("活动不存在", 404)
    if activity.scope != "company" and activity.owner_user_id != user_id:
        raise ActivityError("当前账号无权填写该活动记录", 403)
    row = activity.records.filter(author_user_id=user_id).first()
    _revision(data, row)
    previous = {str(file.pk): file for file in row.attachments.all()} if row else {}
    keep = data.get("keepAttachments", list(previous))
    uploads = request.FILES.getlist("files")
    if not isinstance(keep, list) or any(not isinstance(key, str) or key not in previous for key in keep):
        raise ActivityError("只能保留本条登记的附件")
    if len(keep) != len(set(keep)) or len(keep) + len(uploads) > 8:
        raise ActivityError("每条登记最多保留八个附件")
    if sum(previous[key].size for key in keep) + sum(upload.size for upload in uploads) > 20 * MIB:
        raise ActivityError("每条登记附件合计不能超过 20 MiB")
    upload_types = [_upload_type(upload) for upload in uploads]
    row = row or CrmWorkbenchActivityRecord(activity=activity, author_user_id=user_id)
    row.participants = _text(data, "participants", "参与人", 2000)
    row.process = _text(data, "process", "活动过程", 12000)
    row.outcome = _text(data, "outcome", "活动成果", 12000)
    row.follow_up = _text(data, "followUp", "后续跟进", 12000)
    if not any((row.participants, row.process, row.outcome, row.follow_up, keep, uploads)):
        raise ActivityError("请填写活动登记内容或添加附件")
    if not row._state.adding:
        row.revision += 1
    row.save()
    for key in previous.keys() - set(keep):
        file = previous[key]
        transaction.on_commit(lambda storage=file.file.storage, name=file.file.name: storage.delete(name), robust=True)
        file.delete()
    for upload, (suffix, content_type) in zip(uploads, upload_types):
        attachment = CrmWorkbenchActivityAttachment(record=row, name=upload.name[:255], content_type=content_type, size=upload.size)
        attachment.file.save(f"{uuid4().hex}{suffix}", upload, save=False)
        stored.append((attachment.file.storage, attachment.file.name))
        attachment.save()
    return activity.pk


@csrf_exempt
@require_http_methods(["GET", "PUT", "POST"])
def workbench_activities(request):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    scope = _scope(request)
    if request.method == "GET":
        return JsonResponse(_state(*scope))
    user_id, can_publish, can_create, user_ids = scope
    if not can_create:
        return JsonResponse({"error": "当前账号无权保存活动"}, status=403)
    stored = []
    try:
        data = _payload(request)
        with transaction.atomic():
            if data.get("action") == "saveActivity":
                saved = _save_activity(data, user_id, can_publish, user_ids)
            elif data.get("action") == "saveRecord":
                saved = _save_record(request, data, user_id, can_publish, user_ids, stored)
            else:
                raise ActivityError("无效的活动管理操作")
    except (ActivityError, IntegrityError) as error:
        for storage, name in stored:
            storage.delete(name)
        if isinstance(error, ActivityError):
            return JsonResponse({"error": str(error)}, status=error.status)
        return JsonResponse({"error": "活动已更新，请刷新后重试"}, status=409)
    except Exception:
        for storage, name in stored:
            storage.delete(name)
        raise
    return JsonResponse({**_state(*scope), "savedActivityId": str(saved)})


@require_http_methods(["GET"])
def workbench_activity_attachment(request, activity_id, attachment_id):
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    _, can_publish, _, user_ids = _scope(request)
    attachments = CrmWorkbenchActivityAttachment.objects.filter(
        pk=attachment_id, record__activity_id__in=_activities(can_publish, user_ids).values("pk"), record__activity_id=activity_id,
    )
    if not can_publish:
        attachments = attachments.filter(record__author_user_id__in=user_ids)
    attachment = attachments.first()
    if attachment is None:
        return JsonResponse({"error": "附件不存在"}, status=404)
    try:
        stream = attachment.file.open("rb")
    except FileNotFoundError:
        return JsonResponse({"error": "附件不存在"}, status=404)
    response = FileResponse(stream, as_attachment=True, filename=attachment.name, content_type=attachment.content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
