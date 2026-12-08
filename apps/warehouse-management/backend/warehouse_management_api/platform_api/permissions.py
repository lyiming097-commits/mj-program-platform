from rest_framework.permissions import BasePermission, AllowAny, SAFE_METHODS
from ..access.policies import require_app_admin


class AppAdminPermission(BasePermission):
    def has_permission(self, request, view):
        require_app_admin(request)
        return True


class ReadOrAppAdminPermission(AppAdminPermission):
    def has_permission(self, request, view):
        return True if request.method in SAFE_METHODS else super().has_permission(request, view)


class PublicHealthPermission(AllowAny):
    pass
