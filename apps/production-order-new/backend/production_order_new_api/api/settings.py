from django.db import transaction
from django.http import JsonResponse

from ..models import BusinessSetting
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from ..services import DomainError
from ..services.settings import ensure_default_settings, update_setting, validate_setting_approval_assignees
from ..services.business_roles import (
    list_business_role_access,
    replace_business_role_access,
    replace_business_roles,
)
from .common import actor, api_endpoint, body, require_app_admin


def _serialized(setting):
    return {
        "key": setting.key,
        "group": setting.group,
        "label": setting.label,
        "valueType": setting.value_type,
        "value": setting.value,
        "description": setting.description,
        "sortOrder": setting.sort_order,
        "updatedBy": setting.updated_by,
        "updatedAt": setting.updated_at.isoformat() if setting.updated_at else "",
    }


@api_endpoint(["GET"])
def settings_collection(request):
    ensure_default_settings()
    queryset = BusinessSetting.objects.all()
    group = request.GET.get("group", "")
    if group:
        queryset = queryset.filter(group=group)
    return JsonResponse({"ok": True, "items": [_serialized(item) for item in queryset]})


@api_endpoint(["PUT"])
def setting_detail(request, key):
    require_app_admin(request)
    payload = body(request)
    if key in {"contract_approval", "contract_void"}:
        try:
            _departments, employees, _revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
        validate_setting_approval_assignees(payload.get("value"), employees)
    setting = update_setting(key, payload.get("value"), actor=actor(request)["actor_name"] or actor(request)["actor_id"])
    return JsonResponse({"ok": True, "item": _serialized(setting)})


@api_endpoint(["GET", "PUT"])
@transaction.atomic
def business_roles(request):
    require_app_admin(request)
    payload = body(request) if request.method == "PUT" else None
    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc

    if request.method == "GET":
        result = list_business_role_access()
        return JsonResponse({"ok": True, **result, "orgRevision": org_revision})

    if "systemAdministrators" not in payload:
        assignments = replace_business_roles(
            payload.get("items"),
            organization_snapshot=(_departments, employees, org_revision),
            **actor(request),
        )
        result = list_business_role_access()
        result["items"] = assignments
        return JsonResponse({"ok": True, **result, "orgRevision": org_revision})

    expected_org_revision = str(payload.get("orgRevision") or "").strip()
    current_org_revision = str(org_revision)
    if not expected_org_revision:
        raise DomainError(
            "缺少组织架构版本，请刷新权限页面后再保存",
            code="ORG_REVISION_REQUIRED",
        )
    if expected_org_revision != current_org_revision:
        raise DomainError(
            "组织架构已发生变化，请刷新权限页面后再保存",
            code="ORG_REVISION_CONFLICT",
            status=409,
        )

    result = replace_business_role_access(
        payload.get("items"),
        payload.get("systemAdministrators"),
        employees=employees,
        permission_revision=payload.get("permissionRevision"),
        **actor(request),
    )
    return JsonResponse({"ok": True, **result, "orgRevision": org_revision})
