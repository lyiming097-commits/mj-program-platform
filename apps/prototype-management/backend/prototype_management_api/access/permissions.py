from django.http import JsonResponse
from rest_framework.permissions import BasePermission
from prototype_management_api.access.capabilities import request_has_permission
from .permission_service import APP_PERMISSION_ADMIN, get_request_app_permission
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.http import _error, _org_error


class AppPermissionRequired(BasePermission):
    permission_code = ""
    def has_permission(self, request, view):
        code = self.permission_code if request.method in {"GET", "HEAD", "OPTIONS"} else "requirement.edit"
        return request_has_permission(request, code)

def permission_class(code):
    return type("SoftwarePermission", (AppPermissionRequired,), {"permission_code": code})


def _ensure_app_admin(request) -> JsonResponse | None:
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if permission == APP_PERMISSION_ADMIN:
        return None
    return _error(
        "只有本应用管理员可以配置权限",
        status=403,
        code="APP_ADMIN_REQUIRED",
    )
