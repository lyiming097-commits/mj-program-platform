from django.http import JsonResponse

from .http import extract_request_auth_token
from .introspection import (
    AuthIntrospectionError,
    authentication_error_response,
    introspect_auth_token,
    validate_introspection_identity,
)
from .org_client import AuthOrgClientError


class AuthTokenMiddleware:
    PUBLIC_PATHS = {
        "/api/health",
        "/api/health/",
        "/api/product-archive/health",
        "/api/product-archive/health/",
    }
    PUBLIC_PREFIXES = (
        "/api/internal/product-catalog/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def auth_org_error_response(exc):
        return JsonResponse({
            "ok": False,
            "error": "Auth 组织架构暂时不可用，请稍后重试",
            "message": "Auth 组织架构暂时不可用，请稍后重试",
            "detail": str(exc),
        }, status=503)

    def process_exception(self, _request, exception):
        if isinstance(exception, AuthOrgClientError):
            return self.auth_org_error_response(exception)
        return None

    def __call__(self, request):
        protected_path = request.path.startswith("/api/") or request.path.startswith("/files/product_archive/")
        if request.method == "OPTIONS" or not protected_path:
            return self.get_response(request)
        if request.path in self.PUBLIC_PATHS or any(request.path.startswith(prefix) for prefix in self.PUBLIC_PREFIXES):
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
            identity = introspect_auth_token(token, request_id=request_id)
            claims, user_id, actor_user_id = validate_introspection_identity(identity)
        except AuthIntrospectionError as exc:
            return authentication_error_response(
                str(exc),
                exc.status_code,
                code=exc.code or "AUTH_INTROSPECTION_FAILED",
                request_id=exc.request_id or request_id,
            )

        is_proxying = bool(identity.get("isProxying") is True or actor_user_id != user_id)
        can_use_system_admin = identity.get("canUseSystemAdmin") is True

        request.auth_user_id = user_id
        request.auth_user_name = str(identity.get("name") or identity.get("nick") or "").strip()
        request.auth_actor_user_id = actor_user_id
        request.auth_actor_name = str(identity.get("actorName") or identity.get("actorDisplay") or "").strip()
        request.auth_is_proxy = is_proxying
        request.auth_is_system_admin = can_use_system_admin
        request.auth_can_use_system_admin = can_use_system_admin
        request.auth_token_claims = claims
        request.auth_introspection = identity
        try:
            return self.get_response(request)
        except AuthOrgClientError as exc:
            return self.auth_org_error_response(exc)
