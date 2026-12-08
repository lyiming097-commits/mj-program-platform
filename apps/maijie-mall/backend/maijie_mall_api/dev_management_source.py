from __future__ import annotations

import json
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid

from django.conf import settings
from django.http import StreamingHttpResponse


class DevManagementRequirementError(RuntimeError):
    def __init__(self, message, status=502, code="DEV_MANAGEMENT_REQUEST_FAILED"):
        super().__init__(message)
        self.status = status
        self.code = code


def _source_settings():
    return getattr(settings, "DEV_MANAGEMENT_REQUIREMENTS", {}) or {}


def _source_url(path="", query=None):
    base = str(_source_settings().get("BASE_URL") or "").strip().rstrip("/")
    if not base:
        raise DevManagementRequirementError(
            "产品开发管理系统尚未配置",
            503,
            "DEV_MANAGEMENT_NOT_CONFIGURED",
        )
    url = f"{base}/{str(path or '').lstrip('/')}" if path else base
    if query:
        values = {
            key: value
            for key, value in query.items()
            if value not in (None, "")
        }
        if values:
            url = f"{url}?{urllib.parse.urlencode(values, doseq=True)}"
    return url


def _timeout_seconds():
    try:
        return max(float(_source_settings().get("TIMEOUT_SECONDS", 12)), 0.5)
    except (TypeError, ValueError):
        return 12.0


def _request_id(request):
    return str(request.META.get("HTTP_X_REQUEST_ID") or "").strip()[:64] or uuid.uuid4().hex


def _user_token(request):
    authorization = str(request.META.get("HTTP_AUTHORIZATION") or "").strip()
    parts = authorization.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    cookie_name = str(getattr(settings, "AUTH_COOKIE_NAME", "mj_auth_token") or "mj_auth_token").strip()
    return str(request.COOKIES.get(cookie_name) or "").strip()


def _headers(request, *, content_type="", idempotency_key="", content_length=None):
    service_name = str(getattr(settings, "SERVICE_NAME", "maijie-mall-backend") or "").strip()
    secret = str(getattr(settings, "AUTH_SERVICE_INTROSPECTION_SECRET", "") or "").strip()
    if not service_name or not secret:
        raise DevManagementRequirementError(
            "商城内部服务凭据未配置",
            503,
            "INTERNAL_SERVICE_NOT_CONFIGURED",
        )
    token = _user_token(request)
    if not token:
        raise DevManagementRequirementError("登录已失效", 401, "MISSING_AUTH_TOKEN")
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": _request_id(request),
    }
    if content_type:
        headers["Content-Type"] = content_type
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    if content_length is not None:
        headers["Content-Length"] = str(content_length)
    return headers


def _decode_payload(raw_body):
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DevManagementRequirementError("产品开发管理系统返回了无效数据") from exc
    if not isinstance(payload, dict):
        raise DevManagementRequirementError("产品开发管理系统返回了无效数据")
    return payload


def request_requirement_json(
    request,
    *,
    path="",
    method="GET",
    query=None,
    payload=None,
    raw_body=None,
    content_type="",
    idempotency_key="",
    content_length=None,
    timeout_seconds=None,
):
    data = raw_body
    resolved_content_type = content_type
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        resolved_content_type = "application/json"
    source_request = urllib.request.Request(
        _source_url(path, query),
        data=data,
        method=method,
        headers=_headers(
            request,
            content_type=resolved_content_type,
            idempotency_key=idempotency_key,
            content_length=content_length,
        ),
    )
    try:
        with urllib.request.urlopen(source_request, timeout=timeout_seconds or _timeout_seconds()) as response:
            response_payload = _decode_payload(response.read())
    except urllib.error.HTTPError as exc:
        try:
            error_payload = _decode_payload(exc.read())
        except DevManagementRequirementError:
            error_payload = {}
        message = str(
            error_payload.get("error")
            or error_payload.get("message")
            or "产品开发管理系统拒绝了请求"
        ).strip()
        code = str(error_payload.get("code") or "DEV_MANAGEMENT_REQUEST_REJECTED").strip()
        status = exc.code if exc.code in {400, 401, 403, 404, 409, 413, 422, 429} else 502
        raise DevManagementRequirementError(message, status, code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise DevManagementRequirementError(
            "产品开发管理系统暂时不可用",
            503,
            "DEV_MANAGEMENT_UNAVAILABLE",
        ) from exc

    if response_payload.get("ok") is not True:
        raise DevManagementRequirementError(
            str(response_payload.get("error") or "产品开发管理系统返回失败").strip(),
            502,
            str(response_payload.get("code") or "DEV_MANAGEMENT_REQUEST_FAILED").strip(),
        )
    return response_payload.get("data")


def request_requirement_image(request, *, path, query):
    headers = _headers(request)
    headers["Accept"] = "image/*"
    source_request = urllib.request.Request(_source_url(path, query), headers=headers)
    try:
        source = urllib.request.urlopen(source_request, timeout=_timeout_seconds())
    except urllib.error.HTTPError as exc:
        try:
            payload = _decode_payload(exc.read())
        except DevManagementRequirementError:
            payload = {}
        finally:
            exc.close()
        raise DevManagementRequirementError(
            str(payload.get("error") or "提议图片不可用"),
            exc.code if exc.code in {400, 401, 403, 404, 409, 413, 422, 429} else 502,
            str(payload.get("code") or "MALL_REQUIREMENT_IMAGE_UNAVAILABLE"),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise DevManagementRequirementError("产品开发管理系统暂时不可用", 503, "DEV_MANAGEMENT_UNAVAILABLE") from exc

    content_type = source.headers.get_content_type().lower()
    if content_type not in {"image/jpeg", "image/png", "image/gif", "image/webp", "image/avif", "image/bmp"}:
        source.close()
        raise DevManagementRequirementError("提议图片不可用", 502, "INVALID_REQUIREMENT_IMAGE")

    def chunks():
        try:
            while chunk := source.read(64 * 1024):
                yield chunk
        finally:
            source.close()

    response = StreamingHttpResponse(chunks(), content_type=content_type)
    if content_length := source.headers.get("Content-Length"):
        response["Content-Length"] = content_length
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


__all__ = ["DevManagementRequirementError", "request_requirement_image", "request_requirement_json"]
