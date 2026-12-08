from __future__ import annotations

import json
import re

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from platform_auth.client import extract_request_auth_token

from ..crm_client import CrmProjectClientError, proxy_crm_parity_request
from ..services.sales_record_state import local_sales_records_ready
from .contract_pdf_preview import (
    handle_local_contract_pdf_resource,
    is_local_contract_pdf_resource,
)
from .sales_records import handle_local_sales_resource, is_local_sales_resource
from .opportunity_export import export_opportunity_directory
from ..services.opportunity_bindings import annotate_contract_bindings


_ROUTES = (
    (re.compile(r"^permissions/current$"), frozenset({"GET"})),
    (re.compile(r"^contracts$"), frozenset({"GET", "POST"})),
    (re.compile(r"^contracts/[^/]+/pdf-preview$"), frozenset({"POST"})),
    (re.compile(r"^contracts/[^/]+$"), frozenset({"GET", "PUT", "DELETE"})),
    (re.compile(r"^contracts/[^/]+/attachments$"), frozenset({"GET", "POST"})),
    (re.compile(r"^contracts/[^/]+/attachments/[^/]+$"), frozenset({"GET", "DELETE"})),
    (re.compile(r"^shipment-contracts$"), frozenset({"GET"})),
    (re.compile(r"^shipments$"), frozenset({"GET", "POST"})),
    (re.compile(r"^shipments/[^/]+/attachments/[^/]+$"), frozenset({"GET", "DELETE"})),
    (re.compile(r"^shipments/[^/]+/attachments$"), frozenset({"GET", "POST"})),
    (re.compile(r"^shipments/[^/]+$"), frozenset({"GET", "PUT", "DELETE"})),
    (re.compile(r"^invoice-applications$"), frozenset({"GET", "POST"})),
    (re.compile(r"^invoice-applications/[^/]+/attachment$"), frozenset({"GET", "POST"})),
    (re.compile(r"^invoice-applications/[^/]+$"), frozenset({"GET", "PUT"})),
    (re.compile(r"^payment-records$"), frozenset({"GET", "POST"})),
    (re.compile(r"^payment-records/[^/]+/attachment$"), frozenset({"GET", "POST"})),
    (re.compile(r"^payment-records/[^/]+$"), frozenset({"GET", "PUT"})),
    (re.compile(r"^expense-records$"), frozenset({"GET", "POST"})),
    (re.compile(r"^expense-records/[^/]+/attachments/[^/]+$"), frozenset({"GET", "DELETE"})),
    (re.compile(r"^expense-records/[^/]+/attachments$"), frozenset({"GET", "POST"})),
    (re.compile(r"^expense-records/[^/]+$"), frozenset({"GET", "PUT", "DELETE"})),
    (re.compile(r"^opportunities/contract-attachments/upload$"), frozenset({"POST"})),
    (re.compile(r"^opportunities/[^/]+/contract-attachments/[^/]+$"), frozenset({"GET"})),
    (re.compile(r"^opportunities/[^/]+/contract-pdf-preview$"), frozenset({"POST"})),
    (re.compile(r"^opportunities/[^/]+/solution-products$"), frozenset({"GET"})),
    (re.compile(r"^opportunities/export$"), frozenset({"GET"})),
    (re.compile(r"^opportunities/(?!mall-amounts$|solution-products$)[^/]+$"), frozenset({"GET"})),
    (re.compile(r"^opportunities$"), frozenset({"GET"})),
    (re.compile(r"^customers/[^/]+$"), frozenset({"GET", "POST"})),
    (re.compile(r"^customers$"), frozenset({"GET"})),
    (re.compile(r"^dealers$"), frozenset({"GET"})),
    (re.compile(r"^company-entities$"), frozenset({"GET"})),
    (re.compile(r"^directory/employees$"), frozenset({"GET"})),
    (re.compile(r"^products/[^/]+/image$"), frozenset({"GET"})),
    (re.compile(r"^products$"), frozenset({"GET"})),
    (re.compile(r"^contract-pdf-previews/[^/]+$"), frozenset({"GET"})),
)


def _error(message: str, *, status: int, code: str) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def _allowed_methods(resource: str):
    for pattern, methods in _ROUTES:
        if pattern.fullmatch(resource):
            return methods
    return None


def _rewrite_urls(value):
    if isinstance(value, list):
        return [_rewrite_urls(item) for item in value]
    if isinstance(value, dict):
        return {key: _rewrite_urls(item) for key, item in value.items()}
    if isinstance(value, str) and value.startswith("/api/crm/"):
        return f"/api/production-order-new/crm-parity/{value[len('/api/crm/'):]}"
    return value


def _local_sales_records_ready() -> bool:
    return local_sales_records_ready()


@csrf_exempt
def crm_parity(request, resource: str):
    raw_resource = str(resource or "")
    normalized = raw_resource.strip("/")
    if raw_resource != normalized or not normalized or "\\" in normalized or "//" in normalized or any(
        segment in {"", ".", ".."} for segment in normalized.split("/")
    ):
        return _error("CRM 资源路径不合法", status=404, code="CRM_PARITY_RESOURCE_NOT_FOUND")
    methods = _allowed_methods(normalized)
    if methods is None:
        return _error("无权访问该 CRM 资源", status=404, code="CRM_PARITY_RESOURCE_NOT_FOUND")
    if request.method not in methods:
        response = _error("该 CRM 资源不支持当前请求方法", status=405, code="CRM_PARITY_METHOD_NOT_ALLOWED")
        response["Allow"] = ", ".join(sorted(methods))
        return response

    content_type = str(request.META.get("CONTENT_TYPE") or "").strip()
    raw_body = None
    content_length = ""
    if request.method in {"POST", "PUT"}:
        if not (content_type.startswith("application/json") or content_type.startswith("multipart/form-data")):
            return _error("请求内容类型不受支持", status=415, code="CRM_PARITY_CONTENT_TYPE_UNSUPPORTED")
        if content_type.startswith("multipart/form-data"):
            # Preserve Django's unread request stream. Reading request.body
            # would apply DATA_UPLOAD_MAX_MEMORY_SIZE before CRM can enforce
            # its own per-file and per-record attachment limits.
            raw_body = request
            content_length = str(request.META.get("CONTENT_LENGTH") or "").strip()
        else:
            raw_body = request.body
            content_length = str(len(raw_body))
    is_local_pdf = is_local_contract_pdf_resource(normalized)
    is_local_sales = is_local_sales_resource(normalized)
    if is_local_pdf or is_local_sales:
        if not _local_sales_records_ready():
            return _error(
                "本地销售记录数据库尚未就绪",
                status=503,
                code="SALES_RECORD_SCHEMA_UNAVAILABLE",
            )
        if is_local_pdf:
            response = handle_local_contract_pdf_resource(request, normalized)
            if response is not None:
                return response
        if is_local_sales:
            response = handle_local_sales_resource(request, normalized)
            if response is not None:
                return response
        return _error(
            "本地销售记录资源不存在",
            status=404,
            code="SALES_RECORD_RESOURCE_NOT_FOUND",
        )
    try:
        if normalized == "opportunities/export" and request.GET.get("view") == "list":
            return export_opportunity_directory(request.GET, extract_request_auth_token(request) or "", str(request.headers.get("X-Request-Id") or "")[:64])
        upstream = proxy_crm_parity_request(
            normalized,
            extract_request_auth_token(request) or "",
            method=request.method,
            query_string=str(request.META.get("QUERY_STRING") or ""),
            raw_body=raw_body,
            content_type=content_type,
            content_length=content_length,
            request_id=str(request.headers.get("X-Request-Id") or "").strip()[:64],
        )
    except CrmProjectClientError as exc:
        return _error(str(exc), status=exc.status_code, code=exc.code)

    body = upstream.get("body") or b""
    response_content_type = str(upstream.get("contentType") or "application/octet-stream")
    if response_content_type.lower().startswith("application/json"):
        try:
            parsed = json.loads(body.decode("utf-8") or "{}")
            if normalized == "opportunities" and int(upstream.get("statusCode") or 200) == 200 and isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
                annotate_contract_bindings(parsed["items"])
            body = json.dumps(_rewrite_urls(parsed), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
    response = HttpResponse(
        body,
        status=int(upstream.get("statusCode") or 200),
        content_type=response_content_type,
    )
    disposition = str(upstream.get("contentDisposition") or "").replace("\r", "").replace("\n", "").strip()
    if disposition:
        response["Content-Disposition"] = disposition
    cache_control = str(upstream.get("cacheControl") or "").replace("\r", "").replace("\n", "").strip()
    if normalized == "opportunities":
        response["Cache-Control"] = "private, no-store"
    elif cache_control:
        response["Cache-Control"] = cache_control
    response["Content-Length"] = str(len(body))
    type_options = str(upstream.get("xContentTypeOptions") or "nosniff").replace("\r", "").replace("\n", "").strip()
    response["X-Content-Type-Options"] = type_options or "nosniff"
    return response
