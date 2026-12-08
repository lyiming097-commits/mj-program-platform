from rest_framework.permissions import BasePermission

from ..access.permission_service import request_has_permission, request_can_manage_project, scope_project_queryset
from ..projects.models import DevelopmentProject
from ..shared.exceptions import DomainError
from ..shared.authentication import raw_request
from ..shared.integrations.org_client import AuthOrgClientError


class TemplatePermission(BasePermission):
    @staticmethod
    def project(request):
        value = request.query_params.get("projectId")
        if value is None:
            return None
        try:
            project_id = int(value)
            if project_id < 1:
                raise ValueError
        except (ValueError, TypeError) as exc:
            raise DomainError("项目标识无效", code="INVALID_PROJECT_ID") from exc
        source = raw_request(request)
        project = scope_project_queryset(source, DevelopmentProject.objects.filter(
            pk=project_id, deleted_at__isnull=True,
        )).first()
        if project is None or not request_can_manage_project(source, project):
            raise DomainError("项目不存在或无权限", code="PROJECT_NOT_FOUND", status_code=404)
        return project

    def has_permission(self, request, view):
        code = "template.view" if getattr(view, "action", "") in {"list", "retrieve"} else "template.manage"
        try:
            if code == "template.view" and request.query_params.get("projectId") is not None:
                view.assignment_project = self.project(request)
                return True
            return request_has_permission(raw_request(request), code)
        except AuthOrgClientError:
            return False
