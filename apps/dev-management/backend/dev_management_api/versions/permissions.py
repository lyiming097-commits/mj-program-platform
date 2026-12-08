from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import (
    request_has_permission,
)
from ..shared.authentication import raw_request
from ..shared.integrations.org_client import AuthOrgClientError
from .main_access import can_write_branch, has_main_access


class VersionPermission(BasePermission):
    def has_permission(self, request, view):
        if getattr(view, "action", "") == "retrieve" and request.user and request.user.is_authenticated:
            return True
        if has_main_access(request):
            return True
        try:
            return request_has_permission(raw_request(request), "version.view")
        except AuthOrgClientError:
            return False


class VersionManagePermission(BasePermission):
    def has_permission(self, request, view):
        if getattr(view, "action", "") in {"update", "partial_update", "destroy", "reactivate", "verification", "delete_main"} and request.user and request.user.is_authenticated:
            return True
        # Readers reach object lookup so forbidden IDs remain 404 and read-only writes 403.
        if has_main_access(request):
            return True
        try:
            return request_has_permission(raw_request(request), "version.manage")
        except AuthOrgClientError:
            return False

    def has_object_permission(self, request, view, obj):
        try:
            return can_write_branch(request, getattr(obj, "branch", obj))
        except AuthOrgClientError:
            return False
