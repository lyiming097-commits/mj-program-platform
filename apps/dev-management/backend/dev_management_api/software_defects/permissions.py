from rest_framework.permissions import BasePermission

from ..access.permission_service import request_has_permission, request_software_defect_access
from ..shared.authentication import raw_request
from ..shared.integrations.org_client import AuthOrgClientError


class SoftwareDefectPermission(BasePermission):
    participant_fields = {
        "title", "customerExternalId", "customer", "defectType", "priority",
        "summary", "acceptance", "extension", "attachmentIds",
    }
    action_permissions = {
        "list": "requirement.view",
        "retrieve": "requirement.view",
        "create": "requirement.create",
        "destroy": "requirement.edit",
        "change_product": "requirement.edit",
        "transition": "requirement.review",
        "convert": "requirement.convert",
    }

    def has_permission(self, request, view):
        action = getattr(view, "action", request.method.lower())
        try:
            if action in {"update", "partial_update", "direct_process"}:
                return self._can_update(request)
            if action == "bulk_update":
                if "stage" in request.data:
                    return self._allowed(request, "requirement.review") and self._allowed(
                        request, "requirement.edit",
                    )
                return self._can_update(request)
            code = self.action_permissions.get(action)
            return bool(code and request_has_permission(raw_request(request), code))
        except AuthOrgClientError:
            return False

    def has_object_permission(self, request, view, obj):
        action = getattr(view, "action", request.method.lower())
        if action not in {
            "update", "partial_update", "destroy", "transition", "direct_process",
            "convert", "bulk_update",
        }:
            return True
        try:
            access = request_software_defect_access(raw_request(request), obj)
            if access == "manage":
                return True
            if action == "bulk_update":
                return access == "content" and set(request.data).issubset({
                    "softwareDefectIds", "priority",
                })
            if action == "direct_process":
                return access == "content"
            return (
                access == "content"
                and action == "partial_update"
                and set(request.data.keys()).issubset(self.participant_fields)
            )
        except AuthOrgClientError:
            return False

    @staticmethod
    def _can_update(request):
        source_request = raw_request(request)
        return request_has_permission(source_request, "requirement.edit") or request_has_permission(
            source_request, "requirement.edit.scoped",
        )

    @staticmethod
    def _allowed(request, code):
        return request_has_permission(raw_request(request), code)
