from django.db import transaction
from django.utils import timezone
from .models import PrototypeVersion
from .constants import MAX_DATABASE_ID
from .queries import _get_requirement
from .serializers import parse_version_notes, _attachment_json, parse_version_create, parse_version_update, parse_version_architecture_images
from .services import _actor, _activity, _touch, assert_revision
from . import attachments as attachment_tools
from ..shared.errors import ApiError


def version_create(request, requirement_id):
    notes, files = parse_version_create(request)
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, request.POST)
        if item.deleted_at:
            raise ApiError("已删除的原型不能上传新版本", status=409, code="REQUIREMENT_DELETED")
        user_id, name = _actor(request)
        version = PrototypeVersion.objects.create(requirement=item, number=item.next_version, change_notes=notes,
                                                   created_by=user_id, created_by_name=name)
        attachment_tools.save_attachments(version, files)
        item.next_version += 1
        _touch(item, request)
        _activity(item, request, "version_create", version=f"V{version.number}", changeNotes=notes, files=[f["name"] for f in files])
    return item


def version_update(request, requirement_id, version_id):
    notes, removed_ids, files = parse_version_update(request)
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None or not 0 < version_id <= MAX_DATABASE_ID:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        version = PrototypeVersion.objects.filter(pk=version_id, requirement=item).first()
        if version is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, request.POST)
        if item.deleted_at:
            raise ApiError("请先恢复原型再修改版本", status=409, code="REQUIREMENT_DELETED")
        if version.deleted_at:
            raise ApiError("请先恢复此版本再修改", status=409, code="VERSION_DELETED")
        attachments = list(version.attachments.defer("content"))
        removed = [file for file in attachments if file.pk in removed_ids]
        if len(removed) != len(removed_ids):
            raise ApiError("只能删除此版本的附件", status=400, code="INVALID_ATTACHMENT")
        retained = [file for file in attachments if file.pk not in removed_ids]
        if not any(file.category == "prototype" for file in retained) and not any(file["category"] == "prototype" for file in files):
            raise ApiError("每个版本至少需要一个原型附件", status=400, code="INVALID_ATTACHMENT")
        try:
            attachment_tools._validate_version_limits(len(retained) + len(files), sum(file.size for file in retained) + sum(file["size"] for file in files))
        except ValueError as exc:
            raise ApiError(str(exc), status=400, code="INVALID_ATTACHMENT")
        if notes != version.change_notes or removed or files:
            before = version.change_notes
            version.change_notes = notes
            version.save(update_fields=["change_notes"])
            attachment_tools.remove_attachments(version, removed_ids)
            added = attachment_tools.save_attachments(version, files)
            _touch(item, request)
            _activity(item, request, "version_update", version=f"V{version.number}", before=before, after=notes,
                      added=[_attachment_json(file) for file in added], removed=[_attachment_json(file) for file in removed])
    return item


def version_architecture_images(request, requirement_id, version_id):
    removed_ids, files = parse_version_architecture_images(request)
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None or not 0 < version_id <= MAX_DATABASE_ID:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        version = PrototypeVersion.objects.filter(pk=version_id, requirement=item).first()
        if version is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, request.POST)
        if item.deleted_at:
            raise ApiError("请先恢复原型再维护架构图", status=409, code="REQUIREMENT_DELETED")
        if version.deleted_at:
            raise ApiError("请先恢复此版本再维护架构图", status=409, code="VERSION_DELETED")
        attachments = list(version.attachments.defer("content"))
        removed = [a for a in attachments if a.pk in removed_ids and a.category == "architecture"]
        if len(removed) != len(removed_ids):
            raise ApiError("只能删除此版本的架构图", status=400, code="INVALID_ATTACHMENT")
        retained = [a for a in attachments if a.pk not in removed_ids]
        try:
            attachment_tools._validate_version_limits(len(retained) + len(files), sum(a.size for a in retained) + sum(f["size"] for f in files))
        except ValueError as exc:
            raise ApiError(str(exc), status=400, code="INVALID_ATTACHMENT")
        if removed or files:
            attachment_tools.remove_attachments(version, removed_ids)
            added = attachment_tools.save_attachments(version, files)
            _touch(item, request)
            _activity(item, request, "architecture_update", version=f"V{version.number}",
                      added=[_attachment_json(a) for a in added], removed=[_attachment_json(a) for a in removed])
    return item


def version_item(request, requirement_id, version_id, payload, *, restoring=False):
    if set(payload) - {"revision", "changeNotes"}:
        raise ApiError("此接口仅支持修改版本日志，请在版本修改弹窗维护附件", status=400, code="IMMUTABLE_VERSION_FILES")
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None or not 0 < version_id <= MAX_DATABASE_ID:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        version = PrototypeVersion.objects.filter(pk=version_id, requirement=item).first()
        if version is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, payload)
        if item.deleted_at:
            raise ApiError("请先恢复原型再操作版本", status=409, code="REQUIREMENT_DELETED")
        if restoring:
            if version.deleted_at is None:
                return item
            version.deleted_at, version.deleted_by_name = None, ""
            action, details = "version_restore", {}
        elif request.method == "DELETE":
            if version.deleted_at:
                return item
            version.deleted_at, version.deleted_by_name = timezone.now(), _actor(request)[1]
            action, details = "version_delete", {}
        else:
            if version.deleted_at:
                raise ApiError("请先恢复此版本", status=409, code="VERSION_DELETED")
            notes = parse_version_notes(payload)
            if notes == version.change_notes:
                return item
            action, details = "version_update", {"before": version.change_notes, "after": notes}
            version.change_notes = notes
        version.save()
        _touch(item, request)
        _activity(item, request, action, version=f"V{version.number}", **details)
    return item
