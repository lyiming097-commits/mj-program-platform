from django.db import transaction
from django.utils import timezone
from .models import PrototypeRequirement, PrototypeActivity
from .queries import _get_requirement
from .serializers import FIELD_LABELS, _normalize_fields
from ..shared.errors import ApiError
from ..shared.integrations.org_client import AuthOrgClientError, get_auth_selectable_employee


def _actor(request):
    user_id = str(getattr(request, "auth_user_id", ""))[:64]
    return user_id, str(getattr(request, "auth_user_name", "") or user_id)[:255]


def _activity(requirement, request, action, **details):
    user_id, name = _actor(request)
    PrototypeActivity.objects.create(
        requirement=requirement, action=action, actor_user_id=user_id, actor_name=name,
        operator_user_id=str(getattr(request, "auth_actor_user_id", "") or user_id)[:64],
        operator_name=str(getattr(request, "auth_actor_name", "") or name)[:255], details=details,
    )


def _touch(requirement, request):
    requirement.updated_by, requirement.updated_by_name = _actor(request)
    requirement.revision += 1
    requirement.save()


def assert_revision(item, payload):
    expected = str(payload.get("revision") or "")
    if not expected:
        raise ApiError("缺少记录版本，请重新加载后再操作", status=400, code="REVISION_REQUIRED")
    if expected != str(item.revision):
        raise ApiError("此原型已被其他人更新，请重新加载后核对再保存。当前输入已保留。",
                      status=409, code="REVISION_CONFLICT", revision=str(item.revision))
    return None


def _owner_fields(payload, item=None):
    previous_id = item.owner_user_id if item else ""
    owner_id = payload.get("ownerUserId", previous_id).strip()
    if not owner_id:
        raise ApiError("请选择负责人", status=400, code="OWNER_REQUIRED", field="ownerUserId")
    if item and owner_id == previous_id:
        return {}
    try:
        employee = get_auth_selectable_employee(owner_id)
    except AuthOrgClientError as exc:
        raise ApiError("负责人校验暂时失败，请稍后重试", status=503,
                       code="AUTH_ORG_UNAVAILABLE", field="ownerUserId") from exc
    if employee is None:
        raise ApiError("负责人不存在或已离职、停用，请重新选择", status=400,
                       code="INVALID_OWNER", field="ownerUserId")
    return {"owner_user_id": employee["userId"], "owner_name_snapshot": employee["name"]}

@transaction.atomic
def create_requirement(payload, request):
    try:
        fields = _normalize_fields(payload, creating=True)
    except ValueError as exc:
        raise ApiError(str(exc), status=400, code="INVALID_REQUIREMENT") from exc
    fields.update(_owner_fields(payload))
    user_id, name = _actor(request)
    item = PrototypeRequirement.objects.create(**fields, created_by=user_id, created_by_name=name,
                                              updated_by=user_id, updated_by_name=name)
    _activity(item, request, "create", name=item.name, ownerUserId=item.owner_user_id,
              owner=item.owner_name_snapshot)
    return item


def change_requirement(requirement_id, payload, request):
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, payload)
        if item.deleted_at:
            raise ApiError("请先从回收站恢复此原型", status=409, code="REQUIREMENT_DELETED")
        if request.method == "DELETE":
            item.deleted_at = timezone.now()
            item.deleted_by_name = _actor(request)[1]
            _activity(item, request, "delete", name=item.name)
        else:
            try:
                fields = _normalize_fields(payload)
            except ValueError as exc:
                raise ApiError(str(exc), status=400, code="INVALID_REQUIREMENT")
            changes = {FIELD_LABELS[key]: {"before": getattr(item, key), "after": value}
                       for key, value in fields.items() if getattr(item, key) != value}
            owner_fields = _owner_fields(payload, item)
            if owner_fields:
                changes["负责人"] = {"before": item.owner_name_snapshot, "after": owner_fields["owner_name_snapshot"],
                                    "beforeUserId": item.owner_user_id, "afterUserId": owner_fields["owner_user_id"]}
                fields.update(owner_fields)
            if not changes:
                return item
            for key, value in fields.items():
                setattr(item, key, value)
            _activity(item, request, "update", changes=changes)
        _touch(item, request)
    return item

def restore_requirement(requirement_id, payload, request):
    with transaction.atomic():
        item = _get_requirement(requirement_id, lock=True)
        if item is None:
            raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
        assert_revision(item, payload)
        if item.deleted_at:
            item.deleted_at = None
            item.deleted_by_name = ""
            _activity(item, request, "restore", name=item.name)
            _touch(item, request)
    return item
