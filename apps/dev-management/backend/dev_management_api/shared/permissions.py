from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import request_has_permission
from .integrations.org_client import AuthOrgClientError
from .authentication import raw_request


class AppPermissionRequired(BasePermission):
    permission_code = ""

    def has_permission(self, request, view) -> bool:
        if not self.permission_code:
            return False
        try:
            return bool(request_has_permission(raw_request(request), self.permission_code))
        except AuthOrgClientError:
            return False


def permission_class(permission_code: str):
    return type(
        f"{permission_code.replace('.', '').title()}Permission",
        (AppPermissionRequired,),
        {"permission_code": permission_code},
    )
