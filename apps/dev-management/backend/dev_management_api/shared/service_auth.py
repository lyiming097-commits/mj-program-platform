from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
import uuid

from django.conf import settings


class InternalServiceAuthError(RuntimeError):
    def __init__(
        self,
        message: str,
        status_code: int = 403,
        code: str = "FORBIDDEN",
        request_id: str = "",
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.request_id = request_id


def _setting(name: str, default: str) -> str:
    value = getattr(settings, name, None)
    if value is None:
        value = os.getenv(name, default)
    return str(value).strip()


def _validation_url() -> str:
    return _setting(
        "AUTH_SERVICE_VALIDATION_URL",
        "http://auth-backend:8000/api/internal/auth/service/validate",
    )


def _timeout_seconds() -> float:
    try:
        return max(float(_setting("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3")), 0.5)
    except (TypeError, ValueError):
        return 3.0


def _error_payload(raw_body: bytes) -> dict:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def validate_internal_service_request(request, *, allowed_services=()) -> dict:
    service_name = str(request.headers.get("X-Internal-Service") or "").strip()
    secret = str(request.headers.get("X-Internal-Auth-Secret") or "").strip()
    request_id = str(request.headers.get("X-Request-Id") or "").strip()[:64] or uuid.uuid4().hex
    if not service_name or not secret:
        raise InternalServiceAuthError(
            "Missing internal service credentials",
            403,
            "MISSING_INTERNAL_CREDENTIALS",
            request_id,
        )

    validation_url = _validation_url()
    if not validation_url:
        raise InternalServiceAuthError(
            "Auth service validation is not configured",
            503,
            "AUTH_SERVICE_NOT_CONFIGURED",
            request_id,
        )

    auth_request = urllib.request.Request(
        validation_url,
        data=b"{}",
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Service": service_name,
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": request_id,
        },
    )
    try:
        with urllib.request.urlopen(auth_request, timeout=_timeout_seconds()) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        payload = _error_payload(exc.read())
        status_code = exc.code if exc.code in {400, 401, 403} else 503
        raise InternalServiceAuthError(
            str(payload.get("error") or "Internal service credentials were rejected").strip(),
            status_code,
            str(payload.get("code") or "INTERNAL_SERVICE_REJECTED").strip(),
            request_id,
        ) from exc
    except (
        urllib.error.URLError,
        socket.timeout,
        TimeoutError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as exc:
        raise InternalServiceAuthError(
            "Auth service unavailable",
            503,
            "AUTH_SERVICE_UNAVAILABLE",
            request_id,
        ) from exc

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise InternalServiceAuthError(
            "Internal service credentials were rejected",
            403,
            "INTERNAL_SERVICE_REJECTED",
            request_id,
        )
    verified_service = str(payload.get("serviceName") or "").strip()
    if verified_service != service_name:
        raise InternalServiceAuthError(
            "Internal service identity mismatch",
            403,
            "INTERNAL_SERVICE_MISMATCH",
            request_id,
        )
    allowed = {str(value).strip() for value in allowed_services if str(value).strip()}
    if allowed and verified_service not in allowed:
        raise InternalServiceAuthError(
            "Internal service is not allowed to use this endpoint",
            403,
            "INTERNAL_SERVICE_FORBIDDEN",
            request_id,
        )
    return payload


__all__ = ["InternalServiceAuthError", "validate_internal_service_request"]
