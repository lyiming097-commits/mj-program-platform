from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import (
    get_request_access_context,
    request_has_permission,
    request_task_access,
)
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.authentication import raw_request


class TaskPermission(BasePermission):
    def has_permission(self, request, view):
        action = getattr(view, "action", request.method.lower())
        if action in {"list", "retrieve"}:
            code = "task.view"
            return self._allowed(request, code)
        if action in {"update", "partial_update"}:
            if self._allowed(request, "task.edit"):
                code = "task.assign" if any(
                    key in getattr(request, "data", {})
                    for key in ("assigneeUserId", "assigneeDepartmentId", "assignee")
                ) else "task.edit"
                return self._allowed(request, code)
            return self._allowed(request, "task.edit.scoped")
        if action == "create" and self._allowed(request, "task.edit.scoped"):
            if self._requests_fixed_task(request):
                return False
            source_request = raw_request(request)
            project_id = request.data.get("projectId")
            try:
                return int(project_id) in get_request_access_context(source_request)["participantProjectIds"]
            except (TypeError, ValueError):
                return False
        if action == "destroy" and self._allowed(request, "task.edit.scoped"):
            return True
        return self._allowed(request, "task.edit")

    def has_object_permission(self, request, view, obj):
        action = getattr(view, "action", request.method.lower())
        if action not in {"update", "partial_update", "destroy"} or self._allowed(request, "task.edit"):
            return True
        source_request = raw_request(request)
        access = request_task_access(source_request, obj)
        requested_project_id = request.data.get("projectId")
        if requested_project_id not in (None, ""):
            try:
                if int(requested_project_id) != int(obj.project_id):
                    return False
            except (TypeError, ValueError):
                return False
        return access == "manage"

    @staticmethod
    def _allowed(request, code):
        try:
            return request_has_permission(raw_request(request), code)
        except AuthOrgClientError:
            return False

    @staticmethod
    def _requests_fixed_task(request):
        value = getattr(request, "data", {}).get("isFixed")
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        if isinstance(value, (int, float)):
            return value == 1
        return value is True
