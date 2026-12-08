"""Private, versioned contract uploads on the App's existing persistent volume."""
import hashlib
import uuid
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone

from ..models import ContractRegister, ContractRegisterAttachment
from ..services import DomainError
from .common import actor, api_endpoint, body, error
from .contract_register import access, can_edit, visible_records

MAX_SIZE = 10 * 1024 * 1024
EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".jpg", ".jpeg", ".png", ".webp"}


def root_path():
    return (Path(getattr(settings, "FINANCE_ATTACHMENT_ROOT", settings.BASE_DIR / "finance_attachments")) / "contract-register").resolve()


def serialize_attachment(file):
    return {"id": str(file.pk), "name": file.name, "size": file.size, "uploadedBy": file.created_by_name, "uploadedAt": file.created_at.isoformat(), "downloadUrl": f"/api/production-order-new/contract-register/{file.contract_id}/attachments/{file.pk}"}


def touch(record, request):
    audit = actor(request)
    record.updated_by_id, record.updated_by_name = audit["actor_id"], audit["actor_name"]
    record.save(update_fields=["updated_at", "updated_by_id", "updated_by_name"])


@api_endpoint(["POST"])
def contract_attachments(request, record_id):
    user_id, roles = access(request)
    target = None
    try:
        with transaction.atomic():
            ContractRegister.objects.select_for_update().filter(pk=record_id).first()
            record = visible_records(user_id, roles).get(pk=record_id)
            if not can_edit(record, user_id, roles):
                raise DomainError("当前账号不能修改合同附件", status=403, code="CONTRACT_READ_ONLY")
            if request.POST.get("updatedAt") != record.updated_at.isoformat():
                return error("合同已被更新，请重新打开核对后上传", status=409, code="CONTRACT_CONFLICT")
            upload = request.FILES.get("file")
            if upload is None:
                return error("请选择合同文件", code="ATTACHMENT_REQUIRED")
            name = Path(str(upload.name).replace("\\", "/")).name[:255]
            if Path(name).suffix.lower() not in EXTENSIONS:
                return error("支持 PDF、Word、Excel 和 JPG/PNG/WebP 图片", code="ATTACHMENT_TYPE")
            if not upload.size or upload.size > MAX_SIZE:
                return error("单份合同附件须大于 0 且不超过 10MB", code="ATTACHMENT_SIZE")
            key = f"{record.pk}/{uuid.uuid4().hex}"
            target = root_path() / key
            target.parent.mkdir(parents=True, exist_ok=True)
            digest, size = hashlib.sha256(), 0
            with target.open("xb") as output:
                for chunk in upload.chunks():
                    size += len(chunk)
                    if size > MAX_SIZE:
                        raise DomainError("单份合同附件不能超过 10MB", code="ATTACHMENT_SIZE")
                    digest.update(chunk)
                    output.write(chunk)
            if size == 0:
                raise DomainError("合同附件内容为空", code="ATTACHMENT_SIZE")
            audit = actor(request)
            file = ContractRegisterAttachment.objects.create(contract=record, name=name, size=size, storage_key=key, sha256=digest.hexdigest(), created_by_id=audit["actor_id"], created_by_name=audit["actor_name"], updated_by_id=audit["actor_id"], updated_by_name=audit["actor_name"])
            touch(record, request)
            response = JsonResponse({"ok": True, "item": serialize_attachment(file), "updatedAt": record.updated_at.isoformat()})
        return response
    except Exception as exc:
        if target is not None:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, OSError):
            raise DomainError("合同附件暂时无法保存，请稍后重试", status=503, code="ATTACHMENT_STORAGE_UNAVAILABLE") from exc
        raise


@api_endpoint(["GET", "DELETE"])
def contract_attachment_detail(request, record_id, attachment_id):
    user_id, roles = access(request)
    with transaction.atomic():
        if request.method == "DELETE":
            ContractRegister.objects.select_for_update().filter(pk=record_id).first()
        record = visible_records(user_id, roles).get(pk=record_id)
        file = record.attachments.get(pk=attachment_id, deleted_at__isnull=True)
        if request.method == "DELETE":
            if not can_edit(record, user_id, roles):
                raise DomainError("当前账号不能修改合同附件", status=403, code="CONTRACT_READ_ONLY")
            if body(request).get("updatedAt") != record.updated_at.isoformat():
                return error("合同已被更新，请重新打开核对后删除附件", status=409, code="CONTRACT_CONFLICT")
            audit = actor(request)
            file.deleted_at = timezone.now()
            file.updated_by_id, file.updated_by_name = audit["actor_id"], audit["actor_name"]
            file.save(update_fields=["deleted_at", "updated_at", "updated_by_id", "updated_by_name"])
            touch(record, request)
            return JsonResponse({"ok": True, "updatedAt": record.updated_at.isoformat()})
        path = (root_path() / file.storage_key).resolve()
        if not path.is_relative_to(root_path() / str(record.pk)) or not path.is_file():
            raise DomainError("合同附件文件不存在", status=404, code="ATTACHMENT_NOT_FOUND")
        response = FileResponse(path.open("rb"), as_attachment=True, filename=file.name, content_type="application/octet-stream")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
