"""Authenticated, field-scoped proxies; version data stays in Development Management."""

import json
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from functools import wraps
from http.client import HTTPException
from pathlib import Path

from django.http import JsonResponse, StreamingHttpResponse
from django.urls import reverse

from . import views
from .development_version_fields import DEVELOPMENT_VERSION_KINDS
from .models import ProductArchiveProduct


CHUNK_SIZE = 64 * 1024
MAX_JSON_BYTES = 16 * 1024 * 1024
FILE_HEADERS = (
    "Content-Length", "Content-Disposition", "Content-Security-Policy",
    "Cross-Origin-Resource-Policy", "X-Frame-Options",
)


class VersionReadError(Exception):
    def __init__(self, message, status=503, code="DEVELOPMENT_VERSIONS_UNAVAILABLE"):
        super().__init__(message)
        self.status = status
        self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _open_upstream(path, request_id, *, file=False):
    try:
        secret_file = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET_FILE", "").strip()
        secret = (Path(secret_file).read_text().strip() if secret_file else
                  os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip())
        if not secret:
            raise VersionReadError("开发版本服务暂时不可用，请稍后重试")
        base = os.getenv("DEV_MANAGEMENT_INTERNAL_URL", "http://dev-management-backend:8000").rstrip("/")
        request = urllib.request.Request(base + path, method="GET", headers={
            "X-Internal-Service": "product-archive-backend",
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": request_id,
        })
        return urllib.request.build_opener(NoRedirect()).open(request, timeout=15)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 404 and file:
            raise VersionReadError("版本附件不存在或已不可读取", 404, "ATTACHMENT_NOT_FOUND") from exc
        if exc.code == 400:
            raise VersionReadError("版本分页已变化，请重新加载", 400, "INVALID_PAGE") from exc
        raise VersionReadError("开发版本服务暂时不可用，请稍后重试") from exc
    except (OSError, urllib.error.URLError, socket.timeout, HTTPException, ValueError) as exc:
        raise VersionReadError("开发版本服务暂时不可用，请稍后重试") from exc


def _json(response):
    try:
        with response:
            raw = response.read(MAX_JSON_BYTES + 1)
        if len(raw) > MAX_JSON_BYTES:
            raise ValueError("oversized response")
        payload = json.loads(raw)
        if not isinstance(payload, dict) or payload.get("ok") is not True or not isinstance(payload.get("data"), dict):
            raise ValueError("invalid response")
        return payload["data"]
    except (OSError, HTTPException, ValueError, TypeError) as exc:
        raise VersionReadError("开发版本服务返回异常，请稍后重试") from exc


def version_field_api(view):
    @wraps(view)
    def wrapped(request, pk, main_kind=None, **kwargs):
        request_id = str(request.headers.get("X-Request-Id") or "").strip()[:64] or uuid.uuid4().hex
        try:
            if not views.request_user_id(request):
                raise VersionReadError("请先登录", 401, "MISSING_AUTH_TOKEN")
            if request.method != "GET":
                raise VersionReadError("开发版本仅支持读取", 405, "METHOD_NOT_ALLOWED")
            if main_kind is not None and main_kind not in DEVELOPMENT_VERSION_KINDS:
                raise VersionReadError("主干类型无效", 400, "INVALID_REQUEST")
            product = ProductArchiveProduct.objects.filter(pk=pk, deleted_at__isnull=True).first()
            if product is None:
                raise VersionReadError("产品不存在", 404, "PRODUCT_NOT_FOUND")
            if not views.product_in_managed_domain_scope(request, product):
                raise VersionReadError("当前无该产品管理范围", 403, "FORBIDDEN")
            permissions = views.effective_product_field_permissions(request, product.product_domain)
            allowed_kinds = [kind for kind in DEVELOPMENT_VERSION_KINDS
                             if permissions.get(f"developmentVersions.{kind}", "hidden") in {"readonly", "edit"}]
            if not allowed_kinds or (main_kind is not None and main_kind not in allowed_kinds):
                label = DEVELOPMENT_VERSION_KINDS.get(main_kind, "开发版本")
                raise VersionReadError(f"当前无{label}查看权限", 403, "FIELD_FORBIDDEN")
            if main_kind is None:
                response = view(request, pk, allowed_kinds=allowed_kinds, request_id=request_id, **kwargs)
            else:
                response = view(request, pk, main_kind, request_id=request_id, **kwargs)
        except VersionReadError as exc:
            response = JsonResponse({"ok": False, "code": exc.code, "error": str(exc), "requestId": request_id}, status=exc.status)
            if exc.status == 405:
                response["Allow"] = "GET"
        response["Cache-Control"] = "private, no-store"
        response["X-Request-Id"] = request_id
        response["X-Content-Type-Options"] = "nosniff"
        return response
    return wrapped


def _base_path(pk, main_kind):
    return f"/internal/dev-management/v1/products/{pk}/main-branches/{main_kind}/versions"


@version_field_api
def version_availability(request, pk, *, allowed_kinds, request_id):
    # The existing product endpoint returns counts for every branch regardless of
    # version pagination. One read serves all permitted fields on the product row.
    path = f"/internal/dev-management/v1/products/{pk}/versions?page=1&pageSize=1&includeInactive=true"
    data = _json(_open_upstream(path, request_id))
    try:
        if data["productArchiveId"] != pk or not isinstance(data["branches"], list):
            raise ValueError("wrong product or invalid branches")
        branches, children = {}, {}
        for branch in data["branches"]:
            branch_id, parent_id = branch["id"], branch["parentBranchId"]
            count, main_kind = branch["versionCount"], branch["mainKind"]
            if (type(branch_id) is not int or branch_id <= 0 or branch_id in branches
                    or (parent_id is not None and (type(parent_id) is not int or parent_id <= 0))
                    or type(count) is not int or count < 0
                    or (main_kind is not None and main_kind not in DEVELOPMENT_VERSION_KINDS)):
                raise ValueError("invalid branch")
            branches[branch_id] = branch
            children.setdefault(parent_id, []).append(branch_id)
        available = {}
        for kind in allowed_kinds:
            pending = [branch["id"] for branch in branches.values() if branch["mainKind"] == kind]
            visited = set()
            available[kind] = False
            while pending:
                branch_id = pending.pop()
                if branch_id in visited:
                    continue
                visited.add(branch_id)
                if branches[branch_id]["versionCount"] > 0:
                    available[kind] = True
                    break
                pending.extend(children.get(branch_id, []))
    except (KeyError, TypeError, ValueError) as exc:
        raise VersionReadError("开发版本服务返回异常，请稍后重试") from exc
    return JsonResponse({"ok": True, "data": {"productArchiveId": pk, "available": available}, "requestId": request_id})


@version_field_api
def version_list(request, pk, main_kind, *, request_id):
    values = request.GET.getlist("page")
    page = values[0] if values else "1"
    if len(values) > 1 or len(page) > 9 or not page.isascii() or not page.isdecimal() or int(page) < 1:
        raise VersionReadError("page 必须为正整数", 400, "INVALID_REQUEST")
    query = urllib.parse.urlencode({"page": page, "pageSize": 100, "includeInactive": "true"})
    data = _json(_open_upstream(_base_path(pk, main_kind) + "?" + query, request_id))
    try:
        if data["productArchiveId"] != pk or data["mainKind"] != main_kind:
            raise ValueError("wrong scope")
        branches, items = data["branches"], data["items"]
        if not isinstance(branches, list) or not isinstance(items, list):
            raise ValueError("invalid list")
        if data["page"] != int(page) or type(data["totalPages"]) is not int or data["totalPages"] < data["page"]:
            raise ValueError("invalid pagination")
        branch_ids = set()
        for branch in branches:
            if type(branch["id"]) is not int or branch["id"] <= 0:
                raise ValueError("invalid branch")
            branch_ids.add(branch["id"])
        for item in items:
            if type(item["id"]) is not int or item["id"] <= 0 or item["branchId"] not in branch_ids:
                raise ValueError("invalid version")
            if not isinstance(item["attachments"], list):
                raise ValueError("invalid attachments")
            for attachment in item["attachments"]:
                if type(attachment["id"]) is not int or attachment["id"] <= 0:
                    raise ValueError("invalid attachment")
                args = {"pk": pk, "main_kind": main_kind, "version_id": item["id"], "attachment_id": attachment["id"]}
                attachment["previewUrl"] = reverse("product_archive_development_preview", kwargs=args)
                attachment["downloadUrl"] = reverse("product_archive_development_download", kwargs=args)
    except (KeyError, TypeError, ValueError) as exc:
        raise VersionReadError("开发版本服务返回异常，请稍后重试") from exc
    return JsonResponse({"ok": True, "data": data, "requestId": request_id})


def _chunks(upstream):
    try:
        while chunk := upstream.read(CHUNK_SIZE):
            yield chunk
    finally:
        upstream.close()


@version_field_api
def version_attachment(request, pk, main_kind, version_id, attachment_id, *, request_id, download=False):
    action = "download" if download else "preview"
    path = f"{_base_path(pk, main_kind)}/{version_id}/attachments/{attachment_id}/{action}"
    upstream = _open_upstream(path, request_id, file=True)
    try:
        response = StreamingHttpResponse(_chunks(upstream), content_type=upstream.headers.get("Content-Type", "application/octet-stream"))
        for header in FILE_HEADERS:
            if upstream.headers.get(header):
                response[header] = upstream.headers[header]
        response["X-Accel-Buffering"] = "no"
        response._resource_closers.append(upstream.close)
        return response
    except Exception:
        upstream.close()
        raise
