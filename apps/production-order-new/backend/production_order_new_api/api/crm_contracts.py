import re
import urllib.parse

from django.http import HttpResponse, JsonResponse
from platform_auth.client import extract_request_auth_token

from ..crm_client import (
    CrmProjectClientError,
    create_crm_company_entity,
    download_crm_contract_attachment,
    delete_crm_company_entity,
    get_crm_contract,
    get_crm_company_entity,
    list_crm_contracts,
    list_crm_company_entities,
    preview_crm_contract,
    review_crm_contract,
    get_crm_customer,
    list_crm_customers,
    update_crm_customer,
    update_crm_company_entity,
)
from ..services import DomainError
from .common import api_endpoint, body


def _request_token(request) -> str:
    return extract_request_auth_token(request) or ""


def _request_id(request) -> str:
    return str(request.headers.get("X-Request-Id") or "").strip()[:64]


def _upstream_error(exc: CrmProjectClientError) -> DomainError:
    return DomainError(
        str(exc),
        code=exc.code or "CRM_CONTRACT_SERVICE_ERROR",
        status=exc.status_code,
    )


def _content_disposition(mode: str, raw_value: str) -> str:
    """Keep ASCII filenames simple and emit RFC 5987 for Chinese filenames."""
    raw_value = str(raw_value or "").strip()
    params = raw_value.partition(";")[2].strip()
    if not params:
        return mode
    encoded_match = re.search(r"(?:^|;)\s*filename\*\s*=\s*(?:UTF-8'')?([^;]+)", params, re.IGNORECASE)
    plain_match = re.search(r"(?:^|;)\s*filename\s*=\s*([^;]+)", params, re.IGNORECASE)
    filename_value = (
        encoded_match.group(1)
        if encoded_match
        else plain_match.group(1)
        if plain_match
        else ""
    ).strip().strip('"')
    filename = urllib.parse.unquote(filename_value).replace("\r", "").replace("\n", "").strip()
    if not filename:
        return mode
    if filename.isascii() and all(32 <= ord(char) < 127 for char in filename):
        return f"{mode}; {params}"
    fallback = "".join(
        char if 32 <= ord(char) < 127 and char not in {'"', "\\", ";"} else "_"
        for char in filename
    ).strip(" _") or "download"
    if not any(char.isalnum() for char in fallback):
        suffix = filename.rsplit(".", 1)[-1].strip() if "." in filename else ""
        fallback = f"download.{suffix}" if suffix.isascii() and suffix else "download"
    return f"{mode}; filename=\"{fallback}\"; filename*=UTF-8''{urllib.parse.quote(filename, safe='')}"


@api_endpoint(["GET"])
def crm_customers(request):
    try:
        payload = list_crm_customers(
            {
                "q": request.GET.get("q", ""),
                "name": request.GET.get("name", ""),
                "department": request.GET.get("department", ""),
                "owner": request.GET.get("owner", ""),
                "province": request.GET.get("province", ""),
                "city": request.GET.get("city", ""),
                "level": request.GET.get("level", ""),
                "categoryLevel1": request.GET.get("categoryLevel1", ""),
                "categoryLevel2": request.GET.get("categoryLevel2", ""),
                "categoryLevel1Id": request.GET.get("categoryLevel1Id", ""),
                "categoryLevel2Id": request.GET.get("categoryLevel2Id", ""),
                "includeDeleted": request.GET.get("includeDeleted", ""),
                "onlyDeleted": request.GET.get("onlyDeleted", ""),
                "page": request.GET.get("page", "1"),
                "pageSize": request.GET.get("pageSize", "20"),
                "includeMeta": request.GET.get("includeMeta", "1"),
                "sortKey": request.GET.get("sortKey", ""),
                "sortDirection": request.GET.get("sortDirection", ""),
            },
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["GET", "POST"])
def crm_customer_detail(request, customer_id: str):
    try:
        if request.method == "POST":
            payload = update_crm_customer(
                customer_id,
                body(request),
                _request_token(request),
                request_id=_request_id(request),
            )
        else:
            payload = get_crm_customer(
                customer_id,
                _request_token(request),
                request_id=_request_id(request),
            )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return _json_client_response(payload)


def _json_client_response(payload):
    status_code = getattr(payload, "status_code", 200)
    if not isinstance(status_code, int) or not 100 <= status_code <= 599:
        status_code = 200
    return JsonResponse(payload, status=status_code)


@api_endpoint(["GET", "POST"])
def crm_company_entities(request):
    try:
        if request.method == "POST":
            payload = create_crm_company_entity(
                body(request),
                _request_token(request),
                request_id=_request_id(request),
            )
        else:
            payload = list_crm_company_entities(
                {},
                _request_token(request),
                request_id=_request_id(request),
            )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return _json_client_response(payload)


@api_endpoint(["GET", "PUT", "DELETE"])
def crm_company_entity_detail(request, entity_id: int):
    try:
        if request.method == "PUT":
            payload = update_crm_company_entity(
                entity_id,
                body(request),
                _request_token(request),
                request_id=_request_id(request),
            )
        elif request.method == "DELETE":
            payload = delete_crm_company_entity(
                entity_id,
                _request_token(request),
                request_id=_request_id(request),
            )
        else:
            payload = get_crm_company_entity(
                entity_id,
                _request_token(request),
                request_id=_request_id(request),
            )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return _json_client_response(payload)


@api_endpoint(["GET"])
def crm_contracts(request):
    try:
        payload = list_crm_contracts(
            {
                "q": request.GET.get("q", ""),
                "status": request.GET.get("status", ""),
                "projectName": request.GET.get("projectName", ""),
                "customerName": request.GET.get("customerName", ""),
                "dealerCustomerName": request.GET.get("dealerCustomerName", ""),
                "contractNo": request.GET.get("contractNo", ""),
                "contractType": request.GET.get("contractType", ""),
                "sellerName": request.GET.get("sellerName", ""),
                "signingDate": request.GET.get("signingDate", ""),
                "contractAmount": request.GET.get("contractAmount", ""),
                "projectTotalAmount": request.GET.get("projectTotalAmount", ""),
                "productCount": request.GET.get("productCount", ""),
                "owner": request.GET.get("owner", ""),
                "businessUser": request.GET.get("businessUser", ""),
                "workflowStage": request.GET.get("workflowStage", ""),
                "opportunityId": request.GET.get("opportunityId", ""),
                "page": request.GET.get("page", ""),
                "pageSize": request.GET.get("pageSize", ""),
            },
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["GET"])
def crm_contract_detail(request, contract_id: str):
    try:
        payload = get_crm_contract(
            contract_id,
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["POST"])
def crm_contract_review(request, contract_id: str):
    payload = body(request)
    try:
        response = review_crm_contract(
            contract_id,
            payload,
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc
    return JsonResponse(response)


@api_endpoint(["GET", "POST"])
def crm_contract_preview(request, contract_id: str):
    try:
        upstream = preview_crm_contract(
            contract_id,
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc

    response = HttpResponse(
        upstream["body"],
        content_type=upstream.get("contentType") or "application/pdf",
    )
    mode = "attachment" if request.GET.get("download") == "1" else "inline"
    response["Content-Disposition"] = _content_disposition(mode, upstream.get("contentDisposition"))
    if upstream.get("contentLength"):
        response["Content-Length"] = upstream["contentLength"]
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_endpoint(["GET"])
def crm_contract_attachment(request, contract_id: str, attachment_id: str):
    try:
        upstream = download_crm_contract_attachment(
            contract_id,
            attachment_id,
            _request_token(request),
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _upstream_error(exc) from exc

    response = HttpResponse(
        upstream["body"],
        content_type=upstream.get("contentType") or "application/octet-stream",
    )
    mode = "attachment" if request.GET.get("download") == "1" else "inline"
    response["Content-Disposition"] = _content_disposition(mode, upstream.get("contentDisposition"))
    if upstream.get("contentLength"):
        response["Content-Length"] = upstream["contentLength"]
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
