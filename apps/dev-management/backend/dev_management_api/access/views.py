from rest_framework.response import Response
from rest_framework.views import APIView

from ..shared.integrations.org_client import AuthOrgClientError, build_auth_department_tree, get_auth_organization_snapshot
from ..shared.exceptions import DomainError
from ..shared.authentication import PlatformAuthentication, raw_request
from ..shared.permissions import permission_class
from ..shared.services import actor_id
from .permissions import AppAdminPermission, ConfigurationManagePermission
from .serializers import CanvasPreferenceUpdateSerializer, GeneralConfigurationUpdateSerializer, PermissionReplaceSerializer, RequirementTreePreferenceUpdateSerializer
from .services import AccessService, CanvasPreferenceService, RequirementTreePreferenceService
from .permission_service import visible_employee_user_ids, request_can_use_assignment_directory
from .directory import visible_department_tree, assignment_employee
from ..attachments.retention import VersionAttachmentRetentionService
from ..platform_api.permissions import AuthenticatedPermission


class PermissionsAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AppAdminPermission]

    def get(self, request):
        return Response(AccessService.snapshot())

    def post(self, request):
        serializer = PermissionReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(AccessService.replace(
                items=serializer.validated_data["items"],
                actor_user_id=actor_id(request),
                request=request,
                expected_revision=serializer.validated_data["revision"],
                expected_org_revision=serializer.validated_data["orgRevision"],
            ))
        except (ValueError, AuthOrgClientError) as exc:
            raise DomainError(str(exc), code="INVALID_PERMISSION_RULE") from exc


class PermissionDirectoryAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AppAdminPermission]

    def get(self, request):
        try:
            departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status_code=exc.status_code) from exc
        return Response({
            "departments": build_auth_department_tree(departments),
            "roles": [],
            "employees": employees,
            "directorySource": "auth",
            "orgRevision": org_revision,
        })


class EmployeeDirectoryAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [permission_class("directory.view")]

    def get(self, request):
        purpose = request.query_params.get("purpose", "")
        if purpose not in {"", "assignment"}:
            raise DomainError("人员目录用途无效", code="INVALID_DIRECTORY_PURPOSE")
        assignment = purpose == "assignment"
        if assignment and not request_can_use_assignment_directory(raw_request(request)):
            raise DomainError("没有项目人员指派权限", code="ASSIGNMENT_DIRECTORY_FORBIDDEN", status_code=403)
        try:
            departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status_code=exc.status_code) from exc
        allowed_user_ids = None if assignment else visible_employee_user_ids(raw_request(request))
        if assignment:
            employees = [assignment_employee(row) for row in employees]
        if allowed_user_ids is not None:
            employees = [
                employee for employee in employees
                if str(employee.get("userId") or employee.get("id") or "").strip() in allowed_user_ids
            ]
        result = {"orgRevision": org_revision, "directorySource": "auth"}
        if request.query_params.get("includeDepartments", "").lower() == "true":
            result["departments"] = visible_department_tree(
                departments, employees, restricted=allowed_user_ids is not None,
            )
        if request.query_params.get("includeExternal", "").lower() == "true":
            from .external_people import external_candidates
            employees = [*employees, *external_candidates(request, assignment=assignment)]
        return Response({**result, "items": employees, "count": len(employees)})


class GeneralConfigurationAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [ConfigurationManagePermission]

    def get(self, _request):
        return Response(VersionAttachmentRetentionService.snapshot())

    def patch(self, request):
        serializer = GeneralConfigurationUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(VersionAttachmentRetentionService.update_configuration(
            values=serializer.validated_data["versionAttachmentRetention"],
            expected_revision=serializer.validated_data["revision"],
            request=request,
        ))


class CanvasPreferenceAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        return Response(CanvasPreferenceService.snapshot(request))

    def patch(self, request):
        serializer = CanvasPreferenceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(CanvasPreferenceService.update(
            values=serializer.validated_data["canvasAppearance"],
            expected_revision=serializer.validated_data["revision"],
            request=request,
        ))


class RequirementTreePreferenceAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        return Response(RequirementTreePreferenceService.snapshot(request))

    def patch(self, request):
        serializer = RequirementTreePreferenceUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(RequirementTreePreferenceService.update(
            kind=serializer.validated_data["kind"],
            values=serializer.validated_data["settings"],
            expected_revision=serializer.validated_data["revision"],
            request=request,
        ))
