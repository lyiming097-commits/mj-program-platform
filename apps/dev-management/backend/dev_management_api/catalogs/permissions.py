from rest_framework.permissions import BasePermission

from ..access.permission_service import request_has_permission
from ..shared.authentication import raw_request
from ..shared.integrations.org_client import AuthOrgClientError


class CustomProductCatalogPermission(BasePermission):
    def has_permission(self, request, view):
        try:
            permission = "business.access" if request.method in {"GET", "HEAD", "OPTIONS"} else "requirement.edit"
            return request_has_permission(raw_request(request), permission)
        except AuthOrgClientError:
            return False

    def has_object_permission(self, request, view, obj):
        return self.has_permission(request, view)
