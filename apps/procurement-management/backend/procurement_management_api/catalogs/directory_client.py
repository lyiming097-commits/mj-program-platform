"""Auth-owned company identity directory; procurement never edits platform subjects."""

import json
import os
import urllib.request
import urllib.error
from ..org_client import AuthOrgClientError


def company_subject(subject_id):
    base = os.getenv(
        "AUTH_DIRECTORY_INTERNAL_URL", "http://auth-backend:8000/api/internal/directory"
    ).rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise AuthOrgClientError("Auth 主体目录服务凭据未配置")
    request = urllib.request.Request(
        base + "/company-entities/get",
        data=json.dumps({"id": str(subject_id)}).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": "procurement-management-backend",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise AuthOrgClientError("Auth 主体目录不可用或主体不存在") from exc
    if payload.get("ok") is not True or not isinstance(payload.get("item"), dict):
        raise AuthOrgClientError("Auth 主体目录返回无效资料")
    return payload["item"]


def company_subjects(keyword=""):
    """Search the Auth-owned company subject directory for ledger maintenance."""
    base = os.getenv(
        "AUTH_DIRECTORY_INTERNAL_URL", "http://auth-backend:8000/api/internal/directory"
    ).rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise AuthOrgClientError("Auth 主体目录服务凭据未配置")
    request = urllib.request.Request(
        base + "/company-entities/search",
        data=json.dumps({"keyword": str(keyword or "").strip(), "limit": 50, "offset": 0}).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": "procurement-management-backend",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise AuthOrgClientError("Auth 主体目录不可用") from exc
    if payload.get("ok") is not True or not isinstance(payload.get("items"), list):
        raise AuthOrgClientError("Auth 主体目录返回无效资料")
    return payload["items"]
