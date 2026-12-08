from ..access.permission_service import APP_PERMISSION_ADMIN, get_request_app_permission
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.http import _error
from django.conf import settings


def _authorize(request, *, edit=False, admin=False):
    if not getattr(settings, "PROTOTYPE_LEGACY_ENABLED", False):
        return "", _error("原型管理已切换到学校数据源，请刷新页面。", status=410, code="PROTOTYPE_SOURCE_CHANGED")
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError as exc:
        return "", _error(str(exc), status=503, code="AUTH_ORG_UNAVAILABLE")
    if permission != APP_PERMISSION_ADMIN:
        return permission, _error("只有应用管理员可以执行此操作", status=403, code="APP_ADMIN_REQUIRED")
    return permission, None
