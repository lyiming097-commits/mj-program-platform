from rest_framework.permissions import BasePermission

from ..platform_api.authentication import raw_request
from ..application.errors import DomainError
from .rules import APP_PERMISSION_ADMIN, get_request_app_permission


class PermissionConfigurationAdmin(BasePermission):
    def has_permission(self, request, view):
        if get_request_app_permission(raw_request(request)) != APP_PERMISSION_ADMIN:
            raise DomainError('只有本应用管理员可以配置权限', code='APP_ADMIN_REQUIRED', status_code=403)
        return True
