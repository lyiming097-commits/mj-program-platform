from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import request_has_permission, request_requirement_access
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.authentication import raw_request


class RequirementPermission(BasePermission):
    participant_fields = {
        "title",
        "customerExternalId",
        "customer",
        "productSource",
        "productScopeLevel",
        "productArchiveId",
        "customScopeNodeId",
        "productDomain",
        "productCategoryA",
        "productCategoryB",
        "requirementType",
        "source",
        "priority",
        "summary",
        "acceptance",
        "extension",
        "attachmentIds",
    }
    action_permissions = {
        "list": "requirement.view",
        "retrieve": "requirement.view",
        "mall_statistics": "requirement.view",
        "mall_statistics_export": "requirement.view",
        "create": "requirement.create",
        "destroy": "requirement.edit",
        "change_product": "requirement.edit",
        "transition": "requirement.review",
        "review": "requirement.review",
        "convert": "requirement.convert",
    }

    def has_permission(self, request, view):
        action = getattr(view, "action", request.method.lower())
        if action == "delete_mall_statistics":
            source = raw_request(request)
            return bool(getattr(source, "auth_user_id", "")) and getattr(source, "auth_can_use_system_admin", False) is True
        if action in {"update", "partial_update", "direct_process"}:
            return self._can_update(request)
        if action == "bulk_update":
            if "stage" in request.data:
                return self._allowed(request, "requirement.review") and self._allowed(
                    request, "requirement.edit",
                )
            return self._can_update(request)
        if action == "review":
            return self._allowed(request, "requirement.review") and self._allowed(request, "requirement.edit")
        if action in {"destroy", "transition", "convert"}:
            return self._allowed(request, self.action_permissions[action])
        permission_code = self.action_permissions.get(action)
        if not permission_code:
            return False
        try:
            source_request = raw_request(request)
            if not request_has_permission(source_request, permission_code):
                return False
            return True
        except AuthOrgClientError:
            return False

    def has_object_permission(self, request, view, obj):
        action = getattr(view, "action", request.method.lower())
        if action not in {
            "update", "partial_update", "destroy", "transition", "direct_process",
            "review", "convert", "bulk_update",
        }:
            return True
        try:
            source_request = raw_request(request)
            access = request_requirement_access(source_request, obj)
            if access == "manage":
                return True
            if action == "bulk_update":
                return access == "content" and set(request.data).issubset({"requirementIds", "priority"})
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
        try:
            source_request = raw_request(request)
            return request_has_permission(source_request, "requirement.edit") or request_has_permission(
                source_request,
                "requirement.edit.scoped",
            )
        except AuthOrgClientError:
            return False

    @staticmethod
    def _allowed(request, code):
        try:
            return request_has_permission(raw_request(request), code)
        except AuthOrgClientError:
            return False
