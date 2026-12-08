from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin


class PlatformCompanyDirectoryError(RuntimeError):
    def __init__(self, message, *, status=503, code="PLATFORM_DIRECTORY_UNAVAILABLE"):
        super().__init__(message)
        self.status, self.code = status, code


def error_response(error):
    return JsonResponse({"ok": False, "code": error.code, "error": str(error)}, status=error.status)


class PlatformCompanyDirectoryErrorMiddleware(MiddlewareMixin):
    def process_exception(self, request, exception):
        if isinstance(exception, PlatformCompanyDirectoryError):
            return error_response(exception)
        return None


def query_platform_companies(path, payload):
    base = os.getenv("AUTH_COMPANY_DIRECTORY_URL", "http://auth-backend:8000/api/internal/directory/company-entities").strip().rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not base or not secret:
        raise PlatformCompanyDirectoryError("平台主体接口尚未配置", code="PLATFORM_DIRECTORY_NOT_CONFIGURED")
    try:
        timeout = max(float(os.getenv("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3")), 0.5)
    except ValueError:
        timeout = 3.0
    request = urllib.request.Request(
        f"{base}/{path}", data=json.dumps(payload, separators=(",", ":")).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Internal-Service": os.getenv("SERVICE_NAME", "crm-backend"),
                 "X-Internal-Auth-Secret": secret, "X-Request-Id": uuid.uuid4().hex},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            error = {}
        if not isinstance(error, dict):
            error = {}
        raise PlatformCompanyDirectoryError(
            error.get("error") or "平台主体查询失败", status=exc.code if exc.code in {400, 401, 403, 404, 409} else 503,
            code=error.get("code") or "PLATFORM_DIRECTORY_UNAVAILABLE",
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, ValueError) as exc:
        raise PlatformCompanyDirectoryError("平台主体服务暂不可用") from exc
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise PlatformCompanyDirectoryError("平台主体接口返回格式错误")
    return result


@dataclass(frozen=True)
class PlatformCompanyEntity:
    payload: dict

    @property
    def id(self):
        return self.payload["id"]

    @property
    def pk(self):
        return self.id

    def __getattr__(self, field):
        key = {"company_name": "companyName", "tax_number": "taxNumber", "bank_name": "bankName",
               "bank_account": "bankAccount", "category": "category", "address": "address", "phone": "phone"}.get(field)
        if key is None:
            raise AttributeError(field)
        return str(self.payload.get(key) or "")


def _entity(payload):
    if not isinstance(payload, dict) or type(payload.get("id")) is not int or not payload.get("companyName") or any(
        not isinstance(payload.get(key), str) for key in ("companyName", "taxNumber", "bankName", "bankAccount", "address", "phone")
    ):
        raise PlatformCompanyDirectoryError("平台主体记录格式错误")
    return PlatformCompanyEntity(payload)


def get_company_entity(entity_id):
    try:
        result = query_platform_companies("profiles/get", {"id": entity_id})
    except PlatformCompanyDirectoryError as exc:
        if exc.status == 404 and exc.code == "COMPANY_ENTITY_NOT_FOUND":
            return None
        raise
    return _entity(result.get("item"))


def find_company_entity(name):
    if not name:
        return None
    result = query_platform_companies("profiles/search", {"name": name, "limit": 1})
    items = result.get("items")
    if not isinstance(items, list):
        raise PlatformCompanyDirectoryError("平台主体列表格式错误")
    return _entity(items[0]) if items else None


def list_company_entities(payload):
    result = query_platform_companies("profiles/search", payload)
    if not isinstance(result.get("items"), list) or type(result.get("total")) is not int or not result.get("directoryRevision"):
        raise PlatformCompanyDirectoryError("平台主体列表格式错误")
    for item in result["items"]:
        _entity(item)
    return result


def serialize_company_entity(entity):
    return dict(entity.payload)
