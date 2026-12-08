from __future__ import annotations

from django.db import transaction
from .models import AppConfigurationRevision
from .permission_service import list_app_permission_rules, replace_app_permission_rules
from ..shared.errors import ApiError


APP_CONFIGURATION_PERMISSIONS = "permissions"
PERMISSION_MODEL = "application-administrator-v2"


def _permission_configuration_snapshot() -> tuple[list[dict], str]:
    with transaction.atomic():
        state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
            key=APP_CONFIGURATION_PERMISSIONS,
            defaults={"revision": 1},
        )
        items = list_app_permission_rules()
        revision = str(max(1, int(state.revision or 1)))
    return items, revision


def _lock_configuration_revision(payload: dict):
    expected = str(payload.get("revision") or "").strip()
    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=APP_CONFIGURATION_PERMISSIONS,
        defaults={"revision": 1},
    )
    current = str(max(1, int(state.revision or 1)))
    if not expected:
        raise ApiError(
            "缺少权限配置版本，请刷新后重新编辑",
            status=400,
            code="REVISION_REQUIRED",
            revision=current,
        )
    if expected != current:
        raise ApiError(
            "权限配置已被其他人修改，请刷新后重新编辑",
            status=409,
            code="REVISION_CONFLICT",
            revision=current,
        )
    return state


def _advance_configuration_revision(state: AppConfigurationRevision) -> str:
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return str(state.revision)


def _org_revision_conflict(payload: dict, current_revision: int) -> None:
    expected = str(payload.get("orgRevision") or "").strip()
    current = str(current_revision)
    if not expected:
        raise ApiError(
            "缺少组织架构版本，请刷新权限页面后再保存",
            status=400,
            code="ORG_REVISION_REQUIRED",
            orgRevision=current,
        )
    if expected != current:
        raise ApiError(
            "组织架构已发生变化，请刷新权限页面后再保存",
            status=409,
            code="ORG_REVISION_CONFLICT",
            orgRevision=current,
        )
    return None


@transaction.atomic
def save_permission_configuration(payload, departments, employees, org_revision, actor_user_id, request=None):
    state = _lock_configuration_revision(payload)
    before_items = list_app_permission_rules()
    try:
        items = replace_app_permission_rules(payload['items'], departments=departments,
                                             employees=employees, actor_user_id=actor_user_id)
    except ValueError as exc:
        raise ApiError(str(exc), status=400, code='INVALID_PERMISSION_RULE') from exc
    if request is not None:
        from ..audit.services import record_audit_change
        def snapshot(rows):
            return [{key: row.get(key) for key in ("permission", "scopeType", "targetId", "targetName")} for row in rows]
        record_audit_change(request, object_type="app_permissions", object_id="permissions",
            object_label_snapshot="应用权限配置", action="update",
            before={"rules": snapshot(before_items)}, after={"rules": snapshot(items)})
    return {'ok': True, 'items': items, 'revision': _advance_configuration_revision(state),
            'orgRevision': org_revision, 'permissionModel': PERMISSION_MODEL}
