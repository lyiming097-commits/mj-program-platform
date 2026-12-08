from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import (
    APP_CAPABILITY_PROJECT_EDIT_PARTICIPATING,
    request_can_edit_project,
    request_can_manage_project,
    request_can_manage_project_participants,
    request_has_permission,
)
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.authentication import raw_request


class ProjectPermission(BasePermission):
    action_permissions = {
        "comments": "project.view", "project_comment": "project.view",
        "accept_comment": "project.view", "acknowledge_comment": "project.view", "complete_comment": "project.view",
        "weekly_reports": "project.edit", "weekly_report": "project.edit",
        "task_groups": "project.edit", "task_group": "project.edit",
        "list": "project.view", "retrieve": "project.view", "create": "project.edit",
        "update": "project.edit", "partial_update": "project.edit", "destroy": "project.edit",
        "requirements": "project.edit", "software_defects": "project.edit",
        "create_requirement": "project.edit", "create_software_defect": "project.edit",
        "participants": "project.edit", "unlink_requirement": "project.edit",
        "unlink_software_defect": "project.edit", "stages": "project.edit", "stage": "project.edit", "auto_schedule": "project.edit", "reorder_stage_tasks": "project.edit",
        "outputs": "project.edit", "output": "project.edit", "output_links": "project.edit", "output_link": "project.edit", "progress_logs": "project.edit",
        "advance": "project.advance", "rollback": "project.rollback", "pause": "project.pause",
        "template_sync_preview": "template.manage", "template_sync": "template.manage",
    }

    def has_permission(self, request, view):
        action = getattr(view, "action", request.method.lower())
        permission_code = self.action_permissions.get(action)
        if getattr(view, "action", "") in {"requirements", "software_defects", "participants", "stages", "stage", "outputs", "output", "output_links", "progress_logs", "task_groups"} and request.method == "GET":
            permission_code = "project.view"
        if action == "weekly_reports" and request.method == "GET":
            permission_code = "project.view"
        if not permission_code:
            return False
        try:
            source_request = raw_request(request)
            if request_has_permission(source_request, permission_code):
                return True
            # Detail actions always resolve a scoped project and check the object.
            return action != "create" and request_has_permission(
                source_request,
                APP_CAPABILITY_PROJECT_EDIT_PARTICIPATING,
            )
        except AuthOrgClientError:
            return False

    def has_object_permission(self, request, view, obj):
        action = getattr(view, "action", request.method.lower())
        if action in {"comments", "project_comment", "accept_comment", "acknowledge_comment", "complete_comment"}:
            return True  # Project scope and operation-specific authority are checked under the project lock.
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return True
        try:
            source_request = raw_request(request)
            if action == "participants":
                return request_can_manage_project_participants(source_request, obj)
            if action in {"destroy", "advance", "rollback", "pause", "template_sync_preview", "template_sync"}:
                return request_can_manage_project(source_request, obj)
            return request_can_edit_project(source_request, obj)
        except AuthOrgClientError:
            return False
