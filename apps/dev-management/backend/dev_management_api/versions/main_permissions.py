"""Explicit, global-by-kind policies, separate from all application roles."""
from django.db import transaction
from django.db.models import F
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .main_access import has_main_access, is_system_admin, main_access, user_id
from .models import MaterialDefinition, VersionBranch, VersionMainPermissionPolicy, VersionMainPermissionManagement
from ..shared.authentication import PlatformAuthentication
from ..shared.audit import record_audit_change
from ..shared.exceptions import DomainError
from ..shared.integrations.org_client import (
    AuthOrgClientError, build_auth_department_tree, get_auth_organization_snapshot,
)
from ..platform_api.permissions import AuthenticatedPermission


class PrivateAPIView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class MainAccessAPIView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        response = Response({"ok": True, "access": main_access(request)})
        response["Cache-Control"] = "private, no-store"
        return response


class PolicyUpdateSerializer(serializers.Serializer):
    revision = serializers.IntegerField(min_value=0)
    orgRevision = serializers.IntegerField(min_value=0)
    managers = serializers.ListField(child=serializers.CharField(max_length=64), required=False)
    readers = serializers.ListField(child=serializers.CharField(max_length=64), required=False)
    writers = serializers.ListField(child=serializers.CharField(max_length=64), required=False)


def require_configuration(request):
    if not is_system_admin(request) and not has_main_access(request, "manage"):
        raise DomainError("没有主干权限配置权限", code="HTTP_403", status_code=403)


def organization():
    try:
        return get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status_code=exc.status_code) from exc


def policy_snapshot(kind, row, request, definition=None):
    definition = definition or MaterialDefinition.objects.get(pk=kind, deleted_at__isnull=True)
    return {
        "mainKind": kind, "name": definition.name, "kind": definition.kind,
        "materialArea": definition.material_area, "isActive": definition.is_active,
        "readers": row.readers if row else [],
        "writers": row.writers if row else [], "revision": row.revision if row else 0,
        "canEditAccess": main_access(request)[kind]["manage"],
    }


def can_assign_managers(request, row):
    identity = user_id(request)
    return is_system_admin(request) or bool(identity and row and identity in row.managers)


def management_snapshot(row, request):
    return {"managers": row.managers if row else [], "revision": row.revision if row else 0,
            "canAssignManagers": can_assign_managers(request, row)}


class MainPermissionsAPIView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]

    def get(self, request):
        require_configuration(request)
        rows = {row.main_kind: row for row in VersionMainPermissionPolicy.objects.all()}
        management = VersionMainPermissionManagement.objects.filter(key="default_mains").first()
        return Response({"ok": True, "management": management_snapshot(management, request), "items": [
            policy_snapshot(definition.pk, rows.get(definition.pk), request, definition)
            for definition in MaterialDefinition.objects.filter(deleted_at__isnull=True)
        ]})


class MainPermissionDirectoryAPIView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]

    def get(self, request):
        require_configuration(request)
        departments, employees, revision = organization()
        return Response({"departments": build_auth_department_tree(departments), "employees": employees,
                         "orgRevision": revision, "directorySource": "auth"})


def validated_lists(request, fields):
    if set(request.data) != {"revision", "orgRevision", *fields}:
        raise DomainError("只能提交当前配置区的完整名单", code="INVALID_MAIN_PERMISSION")
    serializer = PolicyUpdateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    values = serializer.validated_data
    _departments, employees, org_revision = organization()
    if values["orgRevision"] != org_revision:
        raise DomainError("组织架构已发生变化，请重新加载并核对", code="ORG_REVISION_CONFLICT", status_code=409)
    valid_ids = {str(item.get("userId") or item.get("id") or "").strip() for item in employees
                 if item.get("active", True) is not False and item.get("isActive", True) is not False}
    normalized = {field: sorted(set(values[field])) for field in fields}
    if any(not identity or identity not in valid_ids for ids in normalized.values() for identity in ids):
        raise DomainError("名单包含无效或已离职员工，请重新选择", code="INVALID_MAIN_PERMISSION_EMPLOYEE")
    return values, normalized, org_revision


def locked_management():
    row, _created = VersionMainPermissionManagement.objects.select_for_update().get_or_create(key="default_mains")
    return row


class MainPermissionManagersAPIView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]

    def patch(self, request):
        management = VersionMainPermissionManagement.objects.filter(key="default_mains").first()
        if not can_assign_managers(request, management):
            raise DomainError("仅系统管理员或现有统一主干权限管理员可维护管理员名单", code="HTTP_403", status_code=403)
        values, normalized, org_revision = validated_lists(request, ("managers",))
        with transaction.atomic():
            row = locked_management()
            if not can_assign_managers(request, row):
                raise DomainError("维护权限管理员名单的权限已被撤销", code="HTTP_403", status_code=403)
            if row.revision != values["revision"]:
                raise DomainError("主干权限已发生变化，请重新加载并核对", code="REVISION_CONFLICT", status_code=409)
            before = {"managers": row.managers}
            if before != normalized:
                row.managers = normalized["managers"]
                row.revision += 1
                row.save()
                record_audit_change(request, object_type="version_main_permission", object_id="default_mains",
                                    object_label_snapshot="版本主干权限管理员", action="update",
                                    summary="统一主干权限管理员名单", before=before, after=normalized)
            return Response({"ok": True, "management": management_snapshot(row, request), "orgRevision": org_revision})


class MainPermissionUpdateAPIView(PrivateAPIView):
    authentication_classes = [PlatformAuthentication]

    def patch(self, request, kind, section):
        if not MaterialDefinition.objects.filter(pk=kind, deleted_at__isnull=True).exists():
            raise DomainError("默认项不存在", code="HTTP_404", status_code=404)
        if section == "managers":
            raise DomainError("权限管理员已合并，请刷新页面后配置", code="MAIN_PERMISSION_ENDPOINT_RETIRED", status_code=410)
        require_configuration(request)
        if not main_access(request)[kind]["manage"]:
            raise DomainError("没有主干名单管理权限", code="HTTP_403", status_code=403)
        fields = ("readers", "writers")
        values, normalized, org_revision = validated_lists(request, fields)
        with transaction.atomic():
            management = locked_management()
            definition = MaterialDefinition.objects.select_for_update().filter(pk=kind, deleted_at__isnull=True).first()
            if definition is None:
                raise DomainError("默认项不存在或已删除", code="HTTP_404", status_code=404)
            if user_id(request) not in management.managers:
                raise DomainError("主干名单管理权限已被撤销", code="HTTP_403", status_code=403)
            row, _created = VersionMainPermissionPolicy.objects.select_for_update().get_or_create(main_kind=kind)
            if row.revision != values["revision"]:
                raise DomainError("主干权限已发生变化，请重新加载并核对", code="REVISION_CONFLICT", status_code=409)
            before = {field: getattr(row, field) for field in fields}
            if before != normalized:
                for field, ids in normalized.items():
                    setattr(row, field, ids)
                row.revision += 1
                row.save()
                record_audit_change(request, object_type="version_main_permission", object_id=kind,
                                    object_label_snapshot=definition.name,
                                    action="update", summary="主干权限名单", before=before, after=normalized)
                MaterialDefinition.objects.filter(pk=kind).update(revision=F("revision") + 1)
            return Response({"ok": True, "item": policy_snapshot(kind, row, request), "orgRevision": org_revision})
