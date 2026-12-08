from __future__ import annotations

from pathlib import Path
import sys

try:
    from platform_auth.client import (
        AUTH_COOKIE_NAME,
        AuthIntrospectionError,
        extract_request_auth_token,
        introspect_auth_token as _introspect_auth_token,
        introspection_secret,
    )
    from platform_auth.middleware import authentication_error_response, validate_introspection_identity
except ModuleNotFoundError as exc:
    if exc.name != "platform_auth":
        raise
    shared_package = Path(__file__).resolve().parents[4] / "packages" / "platform-backend"
    sys.path.insert(0, str(shared_package))
    from platform_auth.client import (
        AUTH_COOKIE_NAME,
        AuthIntrospectionError,
        extract_request_auth_token,
        introspect_auth_token as _introspect_auth_token,
        introspection_secret,
    )
    from platform_auth.middleware import authentication_error_response, validate_introspection_identity


def _introspection_secret() -> str:
    return introspection_secret()


def introspect_auth_token(token: str, *, request_id: str = ""):
    return _introspect_auth_token(
        token,
        request_id=request_id,
        default_service_name="portal-backend",
    )


class PortalAuthMiddleware:
    PUBLIC_PATHS = {
        "/api/health",
        "/api/health/",
        "/api/portal/health",
        "/api/portal/health/",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS" or not request.path.startswith("/api/portal/"):
            return self.get_response(request)

        if request.path in self.PUBLIC_PATHS:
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
            introspection = introspect_auth_token(
                token,
                request_id=request_id,
            )
            claims, user_id, actor_user_id = validate_introspection_identity(introspection)
        except AuthIntrospectionError as exc:
            return authentication_error_response(
                str(exc),
                exc.status_code,
                code=exc.code or "AUTH_INTROSPECTION_FAILED",
                request_id=exc.request_id or request_id,
            )

        request.portal_user_id = user_id
        request.portal_actor_user_id = actor_user_id
        request.portal_is_proxy = bool(introspection.get("isProxying") or actor_user_id != user_id)
        request.portal_auth_claims = claims
        request.portal_auth_introspection = introspection

        return self.get_response(request)
