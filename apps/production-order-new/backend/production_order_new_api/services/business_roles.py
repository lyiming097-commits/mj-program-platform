from django.db import transaction

from ..models import (
    AppBusinessRoleAssignment,
    AppBusinessRoleAudit,
    AppConfigurationRevision,
)
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..permissions import (
    _employee_is_active,
    list_direct_app_administrators,
    replace_direct_app_administrators,
)
from . import DomainError


VALID_ROLES = dict(AppBusinessRoleAssignment.ROLE_CHOICES)
PERMISSION_CONFIGURATION_KEY = "permissions"


def serialize_assignment(item):
    return {
        "id": item.id,
        "employeeId": item.employee_id,
        "employeeName": item.employee_name,
        "role": item.role,
        "roleLabel": item.get_role_display(),
    }


def list_business_roles():
    return [serialize_assignment(item) for item in AppBusinessRoleAssignment.objects.all()]


def _normalize_business_roles(items, employees):
    if not isinstance(items, list):
        raise DomainError("业务角色数据格式错误", code="INVALID_BUSINESS_ROLES")
    if len(items) > 2000:
        raise DomainError("业务角色分配不能超过 2000 条", code="INVALID_BUSINESS_ROLES")
    directory = {
        str(row.get("userId") or row.get("id") or "").strip(): str(
            row.get("rawName") or row.get("name") or ""
        ).strip()
        for row in employees
        if isinstance(row, dict) and _employee_is_active(row)
    }
    normalized = []
    seen = set()
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise DomainError(f"第 {index} 条业务角色格式错误", code="INVALID_BUSINESS_ROLES")
        employee_id = str(item.get("employeeId") or "").strip()
        role = str(item.get("role") or "").strip()
        if employee_id not in directory:
            raise DomainError("业务角色人员不存在、已离职或账号已停用", code="INVALID_BUSINESS_ROLE_EMPLOYEE")
        if role not in VALID_ROLES:
            raise DomainError("业务角色类型无效", code="INVALID_BUSINESS_ROLE")
        key = (employee_id, role)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({
            "employee_id": employee_id,
            "employee_name": directory[employee_id] or employee_id,
            "role": role,
        })
    return normalized


def _replace_normalized_business_roles(normalized, *, actor_id="", actor_name=""):
    before = list_business_roles()
    AppBusinessRoleAssignment.objects.all().delete()
    AppBusinessRoleAssignment.objects.bulk_create([
        AppBusinessRoleAssignment(**item, created_by=actor_id)
        for item in normalized
    ])
    after = list_business_roles()
    AppBusinessRoleAudit.objects.create(
        actor_id=actor_id,
        actor_name=actor_name,
        before_state=before,
        after_state=after,
    )
    return after


@transaction.atomic
def replace_business_roles(items, *, actor_id="", actor_name="", organization_snapshot=None):
    if organization_snapshot is None:
        try:
            organization_snapshot = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
    _departments, employees, _revision = organization_snapshot
    normalized = _normalize_business_roles(items, employees)
    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=PERMISSION_CONFIGURATION_KEY, defaults={"revision": 1},
    )
    saved = _replace_normalized_business_roles(
        normalized,
        actor_id=actor_id,
        actor_name=actor_name,
    )
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return saved


@transaction.atomic
def list_business_role_access():
    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=PERMISSION_CONFIGURATION_KEY,
        defaults={"revision": 1},
    )
    return {
        "items": list_business_roles(),
        "systemAdministrators": list_direct_app_administrators(),
        "permissionRevision": str(max(1, int(state.revision or 1))),
    }


@transaction.atomic
def replace_business_role_access(
    items,
    system_administrators,
    *,
    employees,
    permission_revision,
    actor_id="",
    actor_name="",
):
    normalized_roles = _normalize_business_roles(items, employees)
    if not isinstance(system_administrators, list):
        raise DomainError("系统管理员数据格式错误", code="INVALID_SYSTEM_ADMINISTRATORS")

    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=PERMISSION_CONFIGURATION_KEY,
        defaults={"revision": 1},
    )
    current_revision = str(max(1, int(state.revision or 1)))
    expected_revision = str(permission_revision or "").strip()
    if not expected_revision:
        raise DomainError(
            "缺少权限配置版本，请刷新后重新编辑",
            code="REVISION_REQUIRED",
        )
    if expected_revision != current_revision:
        raise DomainError(
            "权限配置已被其他人修改，请刷新后重新编辑",
            code="REVISION_CONFLICT",
            status=409,
        )

    saved_roles = _replace_normalized_business_roles(
        normalized_roles,
        actor_id=actor_id,
        actor_name=actor_name,
    )
    try:
        saved_administrators = replace_direct_app_administrators(
            system_administrators,
            employees=employees,
            actor_user_id=actor_id,
        )
    except ValueError as exc:
        raise DomainError(
            str(exc),
            code="INVALID_SYSTEM_ADMINISTRATOR",
        ) from exc

    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return {
        "items": saved_roles,
        "systemAdministrators": saved_administrators,
        "permissionRevision": str(state.revision),
    }
