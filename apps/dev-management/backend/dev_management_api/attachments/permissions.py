from __future__ import annotations

from rest_framework.permissions import BasePermission

from ..access.permission_service import (
    get_request_access_context,
    request_can_edit_project,
    request_can_view_attachment,
    request_has_permission,
    request_requirement_access,
    request_software_defect_access,
    request_task_access,
)
from ..projects.models import ProjectStageOutput
from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.authentication import raw_request
from ..tasks.models import ProjectTask
from ..versions.models import VersionLog
from .models import DevelopmentMaterialFolder
from ..versions.main_access import can_write_branch, has_main_access, protected_attachment_allowed, attachment_kinds


class AttachmentPermission(BasePermission):
    @staticmethod
    def allowed(request, code):
        try:
            return request_has_permission(raw_request(request), code)
        except AuthOrgClientError:
            return False

    def has_permission(self, request, view):
        action = getattr(view, "action", "")
        if action in {"retrieve", "download", "preview", "update", "partial_update", "destroy", "link"} and request.user and request.user.is_authenticated:
            identity = getattr(view, "kwargs", {}).get("pk")
            if str(identity or "").isdigit() and attachment_kinds(request).get(int(identity)):
                return True  # Scoped lookup returns 404 before any protected object mutation.
        if request.method == "GET" or action in {"download", "preview"}:
            return has_main_access(request) or self.allowed(request, "business.access") or self.allowed(request, "version.view")
        if action in {"create", "link"} and request.data.get("entityType") in {"version", "developmentMaterialFolder", "projectWeeklyReportDraft"}:
            return self._can_manage_target(request)
        if action in {"update", "partial_update", "destroy"} and has_main_access(request, "write"):
            return True
        if any(self.allowed(request, code) for code in ("requirement.edit", "task.edit", "project.edit", "version.manage")):
            return True
        if action in {"create", "link"}:
            return self._can_manage_target(request)
        if action in {"update", "partial_update", "destroy"}:
            return self.allowed(request, "attachment.manage.scoped")
        return False

    def has_object_permission(self, request, view, obj):
        action = getattr(view, "action", "")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (obj.weekly_report_links.exists() or hasattr(obj, "weekly_report_upload")):
            # Only staged files may be discarded through the generic delete API.
            if action != "destroy" or not hasattr(obj, "weekly_report_upload"):
                return False
            from ..projects.weekly_reports import draft_owner
            draft = obj.weekly_report_upload
            return all(getattr(draft, key) == value for key, value in draft_owner(request).items()) and request_can_edit_project(raw_request(request), draft.project)
        if action in {"download", "preview"} or request.method in {"GET", "HEAD", "OPTIONS"}:
            try:
                return request_can_view_attachment(raw_request(request), obj)
            except AuthOrgClientError:
                return False
        material_unlink = request.method == "DELETE" and request.data.get("entityType") == "developmentMaterialFolder"
        if material_unlink:
            # Removing this relation neither changes bytes nor any version record.
            return self._can_manage_target(request) and protected_attachment_allowed(request, obj)
        if not protected_attachment_allowed(request, obj, write=True):
            return False
        if obj.development_material_links.exists():
            from ..development_materials.services import allowed
            if any(not allowed(request, write=True, workspace=link.workspace)
                   for link in obj.development_material_links.select_related("workspace")):
                return False
        if action == "link":
            ordinary_global_unlink = request.method == "DELETE" and request.data.get("entityType") != "version" and any(
                self.allowed(request, code) for code in ("requirement.edit", "task.edit", "project.edit", "version.manage")
            )
            if not ordinary_global_unlink and not self._can_manage_target(request):
                return False
            if obj.version_links.exists():
                return self._can_manage_attachment(request, obj)
            if any(self.allowed(request, code) for code in ("requirement.edit", "task.edit", "project.edit", "version.manage")):
                return True
            source = raw_request(request)
            if not self._has_any_links(obj) and obj.uploaded_by_user_id in {
                str(getattr(source, "auth_user_id", "")), str(getattr(source, "auth_actor_user_id", "")),
            }:
                return True
            return self._can_manage_attachment(request, obj)
        if obj.version_links.exists():
            return self._can_manage_attachment(request, obj)
        if any(self.allowed(request, code) for code in ("requirement.edit", "task.edit", "project.edit", "version.manage")):
            return True
        if action == "link":
            return self._can_manage_target(request)
        return self._can_manage_attachment(request, obj)

    @staticmethod
    def _has_any_links(attachment):
        return any(manager.exists() for manager in (
            attachment.requirement_links, attachment.software_defect_links, attachment.task_links,
            attachment.stage_output_links, attachment.version_links, attachment.development_material_links,
            attachment.weekly_report_links,
        ))

    @staticmethod
    def _can_manage_target(request):
        entity_type = request.data.get("entityType")
        entity_id = request.data.get("entityId")
        source_request = raw_request(request)
        if not entity_type or not entity_id:
            return False
        if entity_type == "projectWeeklyReportDraft":
            from ..projects.models import DevelopmentProject
            project = DevelopmentProject.objects.filter(pk=entity_id, deleted_at__isnull=True).first()
            return project is not None and request_can_edit_project(source_request, project)
        if entity_type == "requirement":
            requirement = DevelopmentRequirement.objects.filter(
                pk=entity_id,
                deleted_at__isnull=True,
            ).first()
            return requirement is not None and request_requirement_access(source_request, requirement) in {
                "manage", "content",
            }
        if entity_type == "softwareDefect":
            defect = SoftwareDefect.objects.filter(
                pk=entity_id, deleted_at__isnull=True,
            ).first()
            return defect is not None and request_software_defect_access(source_request, defect) in {
                "manage", "content",
            }
        if entity_type == "task":
            task = ProjectTask.objects.select_related("project").filter(
                pk=entity_id,
                deleted_at__isnull=True,
            ).first()
            return task is not None and request_task_access(source_request, task) == "manage"
        if entity_type == "stageOutput":
            output = ProjectStageOutput.objects.select_related("project_stage__project").filter(
                pk=entity_id,
                project_stage__project__deleted_at__isnull=True,
            ).first()
            return output is not None and request_can_edit_project(
                source_request,
                output.project_stage.project,
            )
        if entity_type == "version":
            version = VersionLog.objects.select_related("branch").filter(
                pk=entity_id,
                deleted_at__isnull=True,
                branch__deleted_at__isnull=True,
            ).first()
            return version is not None and can_write_branch(source_request, version.branch)
        if entity_type == "developmentMaterialFolder":
            from ..development_materials.services import allowed
            folder = DevelopmentMaterialFolder.objects.select_related("workspace").filter(
                pk=entity_id, deleted_at__isnull=True,
            ).first()
            return bool(folder and folder.workspace.deleted_at is None and allowed(request, write=True, workspace=folder.workspace))
        return False

    @staticmethod
    def _can_manage_attachment(request, attachment):
        source_request = raw_request(request)
        requirement_links = list(
            attachment.requirement_links.select_related("requirement").all()
        )
        software_defect_links = list(
            attachment.software_defect_links.select_related("software_defect").all()
        )
        task_links = list(
            attachment.task_links.select_related("task__project").all()
        )
        output_links = list(
            attachment.stage_output_links.select_related("stage_output__project_stage__project").all()
        )
        version_links = list(
            attachment.version_links.select_related("version_log__branch").all()
        )
        material_links = list(attachment.development_material_links.select_related("workspace").all())
        has_links = bool(
            requirement_links or software_defect_links or task_links or output_links or version_links or material_links
        )
        if any(
            request_requirement_access(source_request, link.requirement) not in {"manage", "content"}
            for link in requirement_links
        ):
            return False
        if any(
            request_software_defect_access(source_request, link.software_defect) not in {"manage", "content"}
            for link in software_defect_links
        ):
            return False
        if any(request_task_access(source_request, link.task) != "manage" for link in task_links):
            return False
        if any(
            not request_can_edit_project(source_request, link.stage_output.project_stage.project)
            for link in output_links
        ):
            return False
        if any(
            not can_write_branch(source_request, link.version_log.branch)
            for link in version_links
        ):
            return False
        if material_links:
            from ..development_materials.services import allowed
            if any(not allowed(request, write=True, workspace=link.workspace) for link in material_links):
                return False
        if has_links:
            return True
        user_id = str(getattr(source_request, "auth_user_id", "") or "").strip()
        context = get_request_access_context(source_request)
        return (
            bool(user_id)
            and attachment.uploaded_by_user_id == user_id
            and bool(context["participantProjectIds"])
        )
