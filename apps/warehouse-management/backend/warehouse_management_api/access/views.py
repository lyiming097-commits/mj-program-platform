from uuid import uuid4
from django.db import transaction
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from ..platform_api.authentication import raw_request
from ..platform_api.org_client import AuthOrgClientError, get_auth_organization_snapshot, build_auth_department_tree
from ..companies.models import WarehouseCompany
from .models import AppConfigurationRevision, WarehouseUserPreference
from .rules import list_app_permission_rules, replace_app_permission_rules
from .permissions import PermissionConfigurationAdmin
from .serializers import (
    PermissionWriteSerializer, PermissionSnapshotSerializer,
    PermissionWriteResponseSerializer, PermissionDirectoryResponseSerializer,
    UserPreferenceWriteSerializer, UserPreferenceResponseSerializer,
)


def error(request, message, code, status=400, **extra):
    return Response({'ok': False, 'error': message, 'code': code,
                     'requestId': str(request.headers.get('X-Request-Id') or uuid4().hex)[:64], **extra}, status=status)


def _lock_configuration_revision():
    state, _ = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key='permissions', defaults={'revision': 1})
    return state


class AdminAccessView(APIView):
    permission_classes = [IsAuthenticated, PermissionConfigurationAdmin]


def _preference_user_id(request):
    identity = raw_request(request)
    return str(
        getattr(identity, 'auth_actor_user_id', '')
        or getattr(identity, 'auth_user_id', '')
        or ''
    ).strip()


def _preference_response(preference):
    return UserPreferenceResponseSerializer({
        'ok': True,
        'preferredCompanyId': preference.company_id if preference and preference.company_id else None,
        'updatedAt': preference.updated_at if preference else None,
    }).data


class UserPreferenceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_id = _preference_user_id(request)
        if not user_id:
            return error(request, '登录用户身份缺失', 'UNAUTHORIZED', 401)
        preference = WarehouseUserPreference.objects.select_related('company').filter(user_id=user_id).first()
        return Response(_preference_response(preference))

    def put(self, request):
        user_id = _preference_user_id(request)
        if not user_id:
            return error(request, '登录用户身份缺失', 'UNAUTHORIZED', 401)
        serializer = UserPreferenceWriteSerializer(data=request.data)
        if not serializer.is_valid():
            details = serializer.errors.get('non_field_errors') or next(iter(serializer.errors.values()))
            message = details[0] if isinstance(details, (list, tuple)) else details
            return error(request, str(message), 'INVALID_REQUEST')
        preferred = serializer.validated_data['preferredCompanyId']
        preferred = str(preferred).strip() if preferred is not None else ''
        if preferred in ('', 'all'):
            company = None
        else:
            try:
                company = WarehouseCompany.objects.get(pk=preferred)
            except (WarehouseCompany.DoesNotExist, ValueError):
                return error(request, '所选公司不存在', 'INVALID_COMPANY')
        with transaction.atomic():
            preference, _created = WarehouseUserPreference.objects.select_for_update().get_or_create(
                user_id=user_id,
                defaults={'company': company},
            )
            if preference.company_id != (company.pk if company else None):
                preference.company = company
                preference.save(update_fields=['company', 'updated_at'])
        return Response(_preference_response(preference))


class PermissionsView(AdminAccessView):
    def get(self, request):
        with transaction.atomic():
            state = _lock_configuration_revision()
            return Response(PermissionSnapshotSerializer({
                'items': list_app_permission_rules(),
                'revision': str(max(1, int(state.revision or 1))),
            }).data)

    def post(self, request):
        if not isinstance(request.data, dict):
            return error(request, '请求 JSON 格式错误', 'INVALID_JSON')
        if not isinstance(request.data.get('items'), list):
            return error(request, '权限数据格式错误', 'INVALID_PERMISSION_ITEMS')
        schema = PermissionWriteSerializer(data=request.data)
        schema.is_valid(raise_exception=True)
        payload = schema.validated_data
        try:
            departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return error(request, str(exc), 'AUTH_ORG_UNAVAILABLE', exc.status_code)
        expected = str(payload.get('orgRevision') or '').strip()
        if not expected:
            return error(request, '缺少组织架构版本，请刷新权限页面后再保存', 'ORG_REVISION_REQUIRED', orgRevision=str(org_revision))
        if expected != str(org_revision):
            return error(request, '组织架构已发生变化，请刷新权限页面后再保存', 'ORG_REVISION_CONFLICT', 409, orgRevision=str(org_revision))
        with transaction.atomic():
            state = _lock_configuration_revision()
            current = str(max(1, int(state.revision or 1)))
            expected = str(payload.get('revision') or '').strip()
            if not expected:
                return error(request, '缺少权限配置版本，请刷新后重新编辑', 'REVISION_REQUIRED', revision=current)
            if expected != current:
                return error(request, '权限配置已被其他人修改，请刷新后重新编辑', 'REVISION_CONFLICT', 409, revision=current)
            try:
                items = replace_app_permission_rules(payload['items'], departments=departments, employees=employees, actor_user_id=raw_request(request).auth_user_id)
            except ValueError as exc:
                return error(request, str(exc), 'INVALID_PERMISSION_RULE')
            state.revision = max(1, int(state.revision or 1)) + 1
            state.save(update_fields=['revision', 'updated_at'])
        return Response(PermissionWriteResponseSerializer({
            'ok': True, 'items': items, 'revision': str(state.revision), 'orgRevision': org_revision,
        }).data)


class PermissionDirectoryView(AdminAccessView):
    def get(self, request):
        try:
            departments, employees, revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return error(request, str(exc), 'AUTH_ORG_UNAVAILABLE', exc.status_code)
        return Response(PermissionDirectoryResponseSerializer({
            'departments': build_auth_department_tree(departments), 'roles': [],
            'employees': employees, 'directorySource': 'auth', 'orgRevision': revision,
        }).data)
