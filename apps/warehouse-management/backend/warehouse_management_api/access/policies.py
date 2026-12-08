from ..access.rules import APP_PERMISSION_ADMIN, get_request_app_permission
from ..platform_api.authentication import raw_request
from ..application.errors import DomainError


def require_app_admin(request):
    if get_request_app_permission(raw_request(request)) != APP_PERMISSION_ADMIN:
        raise DomainError("需要应用管理员权限", code="APP_ADMIN_REQUIRED", status_code=403)
