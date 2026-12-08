from django.http import HttpResponse, JsonResponse
from platform_auth.client import extract_request_auth_token

from ..product_archive_client import (
    ProductArchiveClientError,
    fetch_product_boms,
    fetch_product_catalog,
    fetch_product_image,
)
from ..services import DomainError
from .common import api_endpoint, positive_int


def _request_id(request) -> str:
    return str(request.headers.get("X-Request-Id") or "").strip()[:64]


@api_endpoint(["GET"])
def product_catalog(request):
    try:
        payload = fetch_product_catalog(
            {
                "q": request.GET.get("q", ""),
                "productDomain": request.GET.get("productDomain", ""),
                "name": request.GET.get("name", ""),
                "model": request.GET.get("model", ""),
                "kingdeeCode": request.GET.get("kingdeeCode", ""),
                "lifecycle": request.GET.get("lifecycle", ""),
                "categoryA": request.GET.get("categoryA", ""),
                "categoryB": request.GET.get("categoryB", ""),
                "page": positive_int(request.GET.get("page"), 1, maximum=100000),
                "pageSize": positive_int(request.GET.get("pageSize"), 20, maximum=200),
                "excludeEliminated": "true",
            },
            request_id=_request_id(request),
        )
    except ProductArchiveClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "PRODUCT_ARCHIVE_SERVICE_ERROR",
            status=exc.status_code,
        ) from exc
    return JsonResponse(payload)


@api_endpoint(["GET"])
def product_catalog_image(request, product_id):
    variant = str(request.GET.get("variant") or "thumbnail").strip().lower()
    if variant not in {"thumbnail", "preview"}:
        raise DomainError(
            "产品图片规格不正确",
            code="INVALID_PRODUCT_IMAGE_VARIANT",
            status=400,
        )
    try:
        raw, content_type = fetch_product_image(
            product_id,
            variant,
            request_id=_request_id(request),
        )
    except ProductArchiveClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "PRODUCT_ARCHIVE_IMAGE_ERROR",
            status=exc.status_code,
        ) from exc
    response = HttpResponse(raw, content_type=content_type)
    response["Content-Length"] = str(len(raw))
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_endpoint(["GET"])
def product_boms(request):
    try:
        payload = fetch_product_boms(
            {
                "productIds": request.GET.get("productIds", ""),
                "kingdeeCodes": request.GET.get("kingdeeCodes", ""),
                "unresolvedKingdeeCodes": request.GET.get("unresolvedKingdeeCodes", ""),
            },
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except ProductArchiveClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "PRODUCT_ARCHIVE_SERVICE_ERROR",
            status=exc.status_code,
        ) from exc
    return JsonResponse(payload)
