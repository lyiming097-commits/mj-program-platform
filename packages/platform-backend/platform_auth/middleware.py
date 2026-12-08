from __future__ import annotations

from typing import Any

from django.http import JsonResponse

from .client import AuthIntrospectionError, extract_request_auth_token, introspect_auth_token


def authentication_error_response(
    message: str,
    status: int,
    *,
    code: str,
    request_id: str = "",
) -> JsonResponse:
    return JsonResponse(
        {"ok": False, "code": code, "error": message, "requestId": request_id},
        status=status,
    )


def validate_introspection_identity(identity: Any) -> tuple[dict[str, Any], str, str]:
    request_id = str(identity.get("requestId") or "").strip() if isinstance(identity, dict) else ""
    if not isinstance(identity, dict):
        raise AuthIntrospectionError(
            "Invalid auth response",
            401,
            code="INVALID_AUTH_RESPONSE",
            request_id=request_id,
        )

    claims = identity.get("claims", {})
    if claims is None:
        claims = {}
    if not isinstance(claims, dict):
        raise AuthIntrospectionError(
            "Invalid auth response",
            401,
            code="INVALID_AUTH_RESPONSE",
            request_id=request_id,
        )

    user_id = str(identity.get("userId") or claims.get("sub") or "").strip()
    if not user_id:
        raise AuthIntrospectionError(
            "Invalid auth response",
            401,
            code="INVALID_AUTH_RESPONSE",
            request_id=request_id,
        )
    actor_user_id = str(identity.get("actorUserId") or claims.get("act") or user_id).strip()
    return claims, user_id, actor_user_id


class AuthTokenMiddleware:
    protected_prefixes = ("/api/",)
    public_paths = {"/api/health", "/api/health/", "/api/health/live", "/api/health/ready"}
    public_prefixes: tuple[str, ...] = ()
    default_service_name = "platform-backend"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS" or not self._is_protected(request.path):
            return self.get_response(request)
        if request.path in self.public_paths or any(
            request.path.startswith(prefix) for prefix in self.public_prefixes
        ):
            return self.get_response(request)

        token = extract_request_auth_token(request)
        if not token:
            return self._error("Missing auth token", 401, code="MISSING_AUTH_TOKEN")
        request_id = str(request.headers.get("X-Request-Id") or "")
        try:
            identity = introspect_auth_token(
                token,
                request_id=request_id,
                default_service_name=self.default_service_name,
            )
            claims, user_id, actor_user_id = validate_introspection_identity(identity)
        except AuthIntrospectionError as exc:
            return self._error(
                str(exc),
                exc.status_code,
                code=exc.code or "AUTH_INTROSPECTION_FAILED",
                request_id=exc.request_id or request_id,
            )

        request.auth_user_id = user_id
        request.auth_user_name = str(identity.get("name") or identity.get("nick") or "").strip()
        request.auth_actor_user_id = actor_user_id
        request.auth_actor_name = str(identity.get("actorName") or identity.get("actorDisplay") or "").strip()
        request.auth_is_proxy = bool(identity.get("isProxying") is True or actor_user_id != user_id)
        request.auth_can_use_system_admin = identity.get("canUseSystemAdmin") is True
        request.auth_is_system_admin = request.auth_can_use_system_admin
        request.auth_token_claims = claims
        request.auth_introspection = identity
        return self.get_response(request)

    def _is_protected(self, path: str) -> bool:
        return any(str(path or "").startswith(prefix) for prefix in self.protected_prefixes)

    @staticmethod
    def _error(message: str, status: int, *, code: str, request_id: str = "") -> JsonResponse:
        return authentication_error_response(
            message,
            status,
            code=code,
            request_id=request_id,
        )
