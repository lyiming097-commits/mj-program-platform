import os
import secrets

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from rest_framework.response import Response
from rest_framework.views import APIView

from ..shared.exceptions import DomainError
from ..shared.permissions import permission_class
from ..shared.authentication import raw_request
from ..access.permission_service import get_request_catalog_product_ids
from .product_archive_client import (
    ProductCatalogError,
    fetch_product_catalog,
    product_catalog_meta,
    product_catalog_taxonomy,
    query_product_catalog,
    query_product_catalog_nodes,
)
from .refresh_service import refresh_product_catalog_with_defaults as refresh_product_catalog
from rest_framework.permissions import BasePermission
from ..versions.main_access import has_main_access


class ArchiveDirectoryReadPermission(BasePermission):
    def has_permission(self, request, view):
        return has_main_access(request) or permission_class("directory.view")().has_permission(request, view)


def _refresh_requested(value) -> bool:
    normalized = str(value or "").strip().casefold()
    if normalized in {"", "0", "false"}:
        return False
    if normalized in {"1", "true"}:
        return True
    raise ProductCatalogError(
        "refresh 仅支持 0 或 1",
        status_code=400,
        code="INVALID_PRODUCT_CATALOG_QUERY",
    )


def _raise_catalog_error(exc: ProductCatalogError) -> None:
    code = exc.code
    if exc.status_code == 400 and code == "PRODUCT_ARCHIVE_UNAVAILABLE":
        code = "INVALID_PRODUCT_CATALOG_QUERY"
    raise DomainError(str(exc), code=code, status_code=exc.status_code) from exc


def _catalog_response(request, data):
    from ..requirements.archive_classification import classification_metadata
    return Response({**data, **classification_metadata(request)})


class ProductCatalogAPIView(APIView):
    permission_classes = [ArchiveDirectoryReadPermission]

    def get(self, request):
        try:
            allowed_product_ids = get_request_catalog_product_ids(raw_request(request))
            # Kept for compatibility. GET endpoints never contact Product Archive.
            _refresh_requested(request.query_params.get("refresh"))
            view = str(request.query_params.get("view") or "").strip()
            query_keys = {
                "productDomain",
                "categoryA",
                "categoryB",
                "q",
                "page",
                "pageSize",
                "activeOnly",
            }
            has_query = any(key in request.query_params for key in query_keys)
            if view and view != "taxonomy":
                raise ProductCatalogError("view 仅支持 taxonomy", status_code=400)
            if view == "taxonomy" and any(
                key in request.query_params for key in query_keys - {"activeOnly"}
            ):
                raise ProductCatalogError("taxonomy 视图不支持分类、搜索或分页参数", status_code=400)
            if view == "taxonomy":
                return _catalog_response(request, {
                    "ok": True,
                    **product_catalog_taxonomy(
                        force_refresh=False,
                        allowed_product_ids=allowed_product_ids,
                        active_only=request.query_params.get("activeOnly"),
                    ),
                })
            if has_query:
                params = {key: request.query_params.get(key) for key in query_keys}
                return _catalog_response(request, {
                    "ok": True,
                    **query_product_catalog(
                        params,
                        force_refresh=False,
                        allowed_product_ids=allowed_product_ids,
                    ),
                })
            catalog = fetch_product_catalog(
                force_refresh=False,
                allowed_product_ids=allowed_product_ids,
            )
        except ProductCatalogError as exc:
            _raise_catalog_error(exc)
        return _catalog_response(request, {
            "source": catalog.get("source", "product-archive"),
            "fetchedAt": catalog.get("fetchedAt") or timezone.now().isoformat(),
            "items": catalog.get("items", []),
            "taxonomy": catalog.get("taxonomy", []),
            "total": catalog.get("total", 0),
            "generation": catalog.get("generation", ""),
            "refreshStatus": catalog.get("refreshStatus", {}),
        })


class ProductCatalogMetaAPIView(APIView):
    permission_classes = [ArchiveDirectoryReadPermission]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get(self, request):
        try:
            return _catalog_response(request, product_catalog_meta())
        except ProductCatalogError as exc:
            _raise_catalog_error(exc)


class ProductCatalogNodesAPIView(APIView):
    permission_classes = [ArchiveDirectoryReadPermission]

    def get(self, request):
        try:
            return _catalog_response(request, {
                "ok": True,
                **query_product_catalog_nodes(
                    request.query_params,
                    allowed_product_ids=get_request_catalog_product_ids(raw_request(request)),
                ),
            })
        except ProductCatalogError as exc:
            _raise_catalog_error(exc)


class ProductCatalogRefreshAPIView(APIView):
    permission_classes = [permission_class("directory.refresh")]

    def post(self, _request):
        try:
            return Response({"ok": True, **refresh_product_catalog()})
        except ProductCatalogError as exc:
            _raise_catalog_error(exc)


@csrf_exempt
def internal_product_catalog_refresh(request):
    if request.method != "POST":
        return JsonResponse(
            {"ok": False, "code": "METHOD_NOT_ALLOWED", "error": "仅支持 POST"},
            status=405,
        )
    expected = os.getenv("DEV_MANAGEMENT_CATALOG_REFRESH_TOKEN", "").strip()
    provided = str(request.headers.get("X-Dev-Management-Catalog-Refresh-Token") or "").strip()
    if not expected or not provided or not secrets.compare_digest(expected, provided):
        return JsonResponse(
            {"ok": False, "code": "INVALID_INTERNAL_REFRESH_TOKEN", "error": "内部刷新凭据无效"},
            status=403,
        )
    try:
        return JsonResponse({"ok": True, **refresh_product_catalog()})
    except ProductCatalogError as exc:
        return JsonResponse(
            {"ok": False, "code": exc.code, "error": str(exc)},
            status=exc.status_code,
        )
