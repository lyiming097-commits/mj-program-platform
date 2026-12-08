from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from typing import Any


AUTH_COOKIE_NAME = os.getenv("AUTH_COOKIE_NAME", "mj_auth_token")


class AuthIntrospectionError(Exception):
    def __init__(self, message: str, status_code: int = 401, *, code: str = "", request_id: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.request_id = request_id


def extract_bearer_token(header_value: str | None) -> str | None:
    if not header_value:
        return None
    parts = header_value.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


def extract_request_auth_token(request) -> str | None:
    return (
        extract_bearer_token(request.META.get("HTTP_AUTHORIZATION"))
        or str(request.COOKIES.get(AUTH_COOKIE_NAME) or "").strip()
        or None
    )


def introspection_url() -> str:
    return os.getenv(
        "AUTH_INTROSPECTION_URL",
        "http://auth-backend:8000/api/internal/auth/introspect",
    ).strip()


def introspection_secret() -> str:
    return os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()


def timeout_seconds() -> float:
    try:
        return max(float(os.getenv("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3").strip()), 0.5)
    except ValueError:
        return 3.0


def _decode_error_payload(raw_body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def introspect_auth_token(
    token: str,
    *,
    request_id: str = "",
    default_service_name: str = "platform-backend",
) -> dict[str, Any]:
    url = introspection_url()
    secret = introspection_secret()
    service_name = os.getenv("SERVICE_NAME", default_service_name).strip() or default_service_name
    if not url or not secret:
        raise AuthIntrospectionError(
            "Auth introspection is not configured",
            503,
            code="AUTH_SERVICE_NOT_CONFIGURED",
        )

    outbound_request_id = str(request_id or "").strip()[:64] or uuid.uuid4().hex
    request = urllib.request.Request(
        url,
        data=json.dumps({"token": token}, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": service_name,
            "X-Request-Id": outbound_request_id,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds()) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        error_payload = _decode_error_payload(exc.read())
        raise AuthIntrospectionError(
            str(error_payload.get("error") or "Auth token rejected by auth center").strip(),
            exc.code if exc.code in {400, 401, 403} else 503,
            code=str(error_payload.get("code") or ""),
            request_id=str(error_payload.get("requestId") or outbound_request_id),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthIntrospectionError(
            "Auth service unavailable",
            503,
            code="AUTH_SERVICE_UNAVAILABLE",
            request_id=outbound_request_id,
        ) from exc

    if not isinstance(payload, dict) or payload.get("ok") is not True:
        error_payload = payload if isinstance(payload, dict) else {}
        raise AuthIntrospectionError(
            str(error_payload.get("error") or "Auth token rejected by auth center").strip(),
            401,
            code=str(error_payload.get("code") or ""),
            request_id=str(error_payload.get("requestId") or outbound_request_id),
        )
    return payload
