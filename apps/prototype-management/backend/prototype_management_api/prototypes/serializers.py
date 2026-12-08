import json
from ..access.permission_service import APP_PERMISSION_ADMIN
from ..shared.errors import ApiError
from .models import PrototypeRequirement
from .queries import _versions_query
from .constants import MAX_DATABASE_ID
from . import attachments


FIELD_LABELS = {"name": "项目名称", "customer": "客户名称", "description": "需求说明", "remarks": "备注", "status": "状态"}


def _attachment_json(item):
    return {"id": item.pk, "name": item.name, "size": item.size, "category": item.category,
            "sha256": item.sha256, "downloadUrl": f"/api/prototype-management/attachments/{item.pk}/download"}


def _version_json(item):
    attachments = list(item.attachments.all())
    return {
        "id": item.pk, "number": item.number, "label": f"V{item.number}", "changeNotes": item.change_notes,
        "createdBy": item.created_by, "createdByName": item.created_by_name,
        "createdAt": item.created_at.isoformat(), "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "deletedByName": item.deleted_by_name,
        "prototypeAttachments": [_attachment_json(a) for a in attachments if a.category == "prototype"],
        "otherAttachments": [_attachment_json(a) for a in attachments if a.category == "other"],
        "architectureAttachments": [_attachment_json(a) for a in attachments if a.category == "architecture"],
    }


def _requirement_json(item, *, latest=None, version_count=0):
    return {
        "id": item.pk, "name": item.name, "customer": item.customer, "description": item.description,
        "remarks": item.remarks, "status": item.status, "statusLabel": item.get_status_display(),
        "ownerUserId": item.owner_user_id, "owner": item.owner_name_snapshot,
        "revision": str(item.revision), "createdBy": item.created_by, "createdByName": item.created_by_name,
        "updatedBy": item.updated_by, "updatedByName": item.updated_by_name,
        "createdAt": item.created_at.isoformat(), "updatedAt": item.updated_at.isoformat(),
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "", "deletedByName": item.deleted_by_name,
        "versionCount": version_count, "latestVersion": _version_json(latest) if latest else None,
    }


def _detail_json(item, permission):
    versions = _versions_query().filter(requirement=item)
    if permission != APP_PERMISSION_ADMIN:
        versions = versions.filter(deleted_at__isnull=True)
    versions = list(versions)
    active = [v for v in versions if v.deleted_at is None]
    result = _requirement_json(item, latest=active[0] if active else None, version_count=len(active))
    result["versions"] = [_version_json(v) for v in versions]
    result["activities"] = [{
        "id": a.pk, "action": a.action, "actorName": a.actor_name,
        "operatorName": a.operator_name if a.operator_user_id != a.actor_user_id else "",
        "details": a.details, "createdAt": a.created_at.isoformat(),
    } for a in item.activities.all()[:100]]
    return result


def _normalize_fields(payload, *, creating=False):
    if set(payload) - set(FIELD_LABELS) - {"revision", "ownerUserId"}:
        raise ValueError("请求包含不支持的字段")
    fields = {}
    for key, label in FIELD_LABELS.items():
        if key not in payload:
            continue
        value = payload[key]
        if not isinstance(value, str):
            raise ValueError(f"{label}必须是文本")
        value = value.strip()
        maximum = 200 if key in {"name", "customer"} else 10000 if key == "description" else 4000
        if len(value) > maximum:
            raise ValueError(f"{label}不能超过 {maximum} 个字符")
        if key == "name" and not value:
            raise ValueError("名称不能为空")
        if key == "status" and value not in PrototypeRequirement.Status.values:
            raise ValueError("状态只能为原型阶段、已开发或已放弃")
        fields[key] = value
    if creating and not fields.get("name"):
        raise ValueError("名称不能为空")
    if "ownerUserId" in payload:
        owner_id = payload["ownerUserId"]
        if not isinstance(owner_id, str) or len(owner_id.strip()) > 64:
            raise ValueError("负责人 ID 必须是 64 字以内的文本")
        if not owner_id.strip():
            raise ValueError("请选择负责人")
    return fields


def parse_version_create(request):
    if set(request.POST) - {"revision", "changeNotes"}:
        raise ApiError("请求包含不支持的字段", status=400, code="INVALID_VERSION")
    notes = str(request.POST.get("changeNotes") or "").strip()
    if not notes:
        raise ApiError("请填写版本更新日志", status=400, code="INVALID_VERSION")
    if len(notes) > 4000:
        raise ApiError("版本更新日志不能超过 4000 个字符", status=400, code="INVALID_VERSION")
    try:
        files = attachments._uploaded_files(request)
    except ValueError as exc:
        raise ApiError(str(exc), status=400, code="INVALID_ATTACHMENT")
    return notes, files


def parse_version_update(request):
    if set(request.POST) - {"revision", "changeNotes", "removeAttachmentIds"}:
        raise ApiError("请求包含不支持的字段", status=400, code="INVALID_VERSION")
    notes = str(request.POST.get("changeNotes") or "").strip()
    if not notes or len(notes) > 4000:
        raise ApiError("请填写 4000 字以内的版本更新日志", status=400, code="INVALID_VERSION")
    try:
        if set(request.FILES) - {"prototypeFiles", "otherFiles", "architectureFiles"}:
            raise ValueError("附件字段无效")
        removed_ids = json.loads(request.POST.get("removeAttachmentIds", "[]"))
        if (not isinstance(removed_ids, list) or len(removed_ids) > attachments.MAX_FILES
                or any(type(pk) is not int or not 0 < pk <= MAX_DATABASE_ID for pk in removed_ids)
                or len(set(removed_ids)) != len(removed_ids)):
            raise ValueError("待删除的附件 ID 无效")
        groups = [(category, request.FILES.getlist(field)) for category, field in
                  [("prototype", "prototypeFiles"), ("other", "otherFiles"), ("architecture", "architectureFiles")]]
        uploaded = [file for _, group in groups for file in group]
        attachments._validate_version_limits(len(uploaded), sum(file.size for file in uploaded))
        files = [attachments._read_attachment(category, file) for category, group in groups for file in group]
    except (ValueError, TypeError) as exc:
        raise ApiError(str(exc), status=400, code="INVALID_ATTACHMENT")
    return notes, removed_ids, files


def parse_version_architecture_images(request):
    try:
        if set(request.POST) - {"revision", "removeAttachmentIds"} or set(request.FILES) - {"architectureFiles"}:
            raise ValueError("请求包含不支持的字段")
        removed_ids = json.loads(request.POST.get("removeAttachmentIds", "[]"))
        if (not isinstance(removed_ids, list) or len(removed_ids) > attachments.MAX_FILES
                or any(type(pk) is not int or not 0 < pk <= MAX_DATABASE_ID for pk in removed_ids)
                or len(set(removed_ids)) != len(removed_ids)):
            raise ValueError("待删除的架构图 ID 无效")
        uploaded = request.FILES.getlist("architectureFiles")
        attachments._validate_version_limits(len(uploaded), sum(f.size for f in uploaded))
        files = [attachments._read_attachment("architecture", f) for f in uploaded]
    except (ValueError, TypeError) as exc:
        raise ApiError(str(exc), status=400, code="INVALID_ATTACHMENT")
    return removed_ids, files


def parse_version_notes(payload):
    notes = payload.get("changeNotes")
    if not isinstance(notes, str) or len(notes) > 4000:
        raise ApiError("版本更新日志必须是 4000 字以内的文本", status=400, code="INVALID_VERSION")
    notes = notes.strip()
    if not notes:
        raise ApiError("请填写版本更新日志", status=400, code="INVALID_VERSION")
    return notes
