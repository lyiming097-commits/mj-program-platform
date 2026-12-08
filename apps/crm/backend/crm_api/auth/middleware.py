from django.conf import settings

from .http import extract_request_auth_token
from .introspection import (
    AuthIntrospectionError,
    authentication_error_response,
    introspect_auth_token,
    validate_introspection_identity,
)
from ..models import CrmOrganizationSyncState, Employee


class AuthTokenMiddleware:
    # These fixed migration endpoints authenticate the calling service in the
    # view and intentionally do not require a browser-user bearer token.
    SERVICE_AUTH_PATHS = {
        "/api/crm/integrations/production-order/export",
        "/api/crm/integrations/production-order/attachments/download",
    }
    SERVICE_AUTH_PREFIXES = (
        "/api/internal/crm/",
    )
    PUBLIC_PATHS = {
        "/api/health",
        "/api/health/",
        "/api/auth/code",
        "/api/dingtalk/check_env",
        "/api/dingtalk/get_user_info_by_code",
        "/api/dingtalk/jsapi_config",
    }
    PUBLIC_PREFIXES = (
        "/api/external-cable-mall/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        protected_path = request.path.startswith("/api/") or request.path.startswith("/images/")
        if request.method == "OPTIONS" or not protected_path:
            return self.get_response(request)

        if (
            request.path in self.PUBLIC_PATHS
            or request.path in self.SERVICE_AUTH_PATHS
            or any(request.path.startswith(prefix) for prefix in self.SERVICE_AUTH_PREFIXES)
            or any(request.path.startswith(prefix) for prefix in self.PUBLIC_PREFIXES)
        ):
            return self.get_response(request)

        token = extract_request_auth_token(request)
        if not token:
            return authentication_error_response(
                "Missing auth token",
                401,
                code="MISSING_AUTH_TOKEN",
            )

        request_id = str(request.headers.get("X-Request-Id") or "")
        try:
            introspection = introspect_auth_token(token, request_id=request_id)
            claims, user_id, actor_user_id = validate_introspection_identity(introspection)
        except AuthIntrospectionError as exc:
            return authentication_error_response(
                str(exc),
                exc.status_code,
                code=exc.code or "AUTH_INTROSPECTION_FAILED",
                request_id=exc.request_id or request_id,
            )

        if settings.CRM_ORGANIZATION_SYNC_BACKGROUND:
            org_revision = introspection.get("orgRevision")
            if type(org_revision) is not int or not CrmOrganizationSyncState.objects.filter(
                state_key=CrmOrganizationSyncState.AUTH_STATE_KEY,
                org_revision=org_revision,
                synced_at__isnull=False,
            ).exists():
                return authentication_error_response(
                    "CRM 组织数据正在更新，请稍后重试",
                    503,
                    code="CRM_ORG_SNAPSHOT_NOT_READY",
                    request_id=request_id,
                )

        employee = Employee.objects.filter(user_id=user_id).only(
            "user_id",
            "status",
            "account_status",
            "auth_version",
        ).first()
        actor_employee = employee if actor_user_id == user_id else Employee.objects.filter(user_id=actor_user_id).only(
            "user_id",
            "status",
            "account_status",
            "auth_version",
        ).first()

        is_proxying = bool(introspection.get("isProxying") is True or actor_user_id != user_id)
        can_use_system_admin = introspection.get("canUseSystemAdmin") is True
        can_manage_platform_settings = introspection.get("canManagePlatformSettings") is True

        request.auth_user_id = user_id
        request.auth_employee = employee
        request.auth_actor_user_id = actor_user_id
        request.auth_actor_employee = actor_employee
        request.auth_is_proxy = is_proxying
        request.auth_is_system_admin = can_use_system_admin
        request.auth_can_use_system_admin = can_use_system_admin
        request.auth_can_manage_platform_settings = can_manage_platform_settings
        request.auth_token_claims = claims
        request.auth_introspection = introspection

        return self.get_response(request)
