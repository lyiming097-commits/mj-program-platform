from __future__ import annotations

import json
import math
import os
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from hashlib import sha256

from django.core.cache import cache


class ProductArchiveClientError(Exception):
    def __init__(self, message: str, status_code: int = 503, code: str = "PRODUCT_ARCHIVE_SERVICE_ERROR"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


CATALOG_REMOTE_PAGE_SIZE = 200
CATALOG_MAX_PAGES = 1000
PRODUCT_IMAGE_VARIANTS = {"thumbnail", "preview"}
PRODUCT_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
DEFAULT_PRODUCT_IMAGE_MAX_BYTES = 8 * 1024 * 1024
DEFAULT_PRODUCT_CATALOG_CACHE_TTL_SECONDS = 60
CATALOG_ELIMINATED_STATES = {
    "淘汰产品",
    "已淘汰",
    "淘汰",
    "停产",
    "下架",
    "停售",
    "已下架",
}


def _base_url() -> str:
    return os.getenv(
        "PRODUCT_ARCHIVE_CATALOG_URL",
        "http://product-archive-backend:8000/api/internal/product-catalog/",
    ).strip().rstrip("/")


def _catalog_products_url() -> str:
    base_url = _base_url()
    if base_url.endswith("/products"):
        return base_url
    return f"{base_url}/products"


def _bom_url() -> str:
    configured = os.getenv("PRODUCT_ARCHIVE_BOM_URL", "").strip().rstrip("/")
    if configured:
        return configured
    catalog_url = _base_url()
    if catalog_url.endswith("/products"):
        return f"{catalog_url[:-len('/products')]}/boms"
    return f"{catalog_url}/boms"


def _public_api_url() -> str:
    return os.getenv(
        "PRODUCT_ARCHIVE_API_URL",
        "http://product-archive-backend:8000/api/product-archive",
    ).strip().rstrip("/")


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("PRODUCT_ARCHIVE_CATALOG_TIMEOUT_SECONDS", "8").strip()), 0.5)
    except ValueError:
        return 8.0


def _image_max_bytes() -> int:
    try:
        configured = int(os.getenv("PRODUCT_ARCHIVE_IMAGE_MAX_BYTES", str(DEFAULT_PRODUCT_IMAGE_MAX_BYTES)).strip())
    except ValueError:
        configured = DEFAULT_PRODUCT_IMAGE_MAX_BYTES
    return max(64 * 1024, min(configured, 50 * 1024 * 1024))


def _catalog_cache_ttl_seconds() -> int:
    try:
        configured = int(os.getenv(
            "PRODUCT_ARCHIVE_CATALOG_CACHE_TTL_SECONDS",
            str(DEFAULT_PRODUCT_CATALOG_CACHE_TTL_SECONDS),
        ).strip())
    except ValueError:
        configured = DEFAULT_PRODUCT_CATALOG_CACHE_TTL_SECONDS
    return max(5, min(configured, 300))


def _internal_secret() -> str:
    return os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()


def _error_payload(raw_body: bytes) -> dict:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _fetch_product_archive_payload(
    url: str,
    params: dict | None = None,
    *,
    request_id: str = "",
) -> dict:
    secret = _internal_secret()
    if not secret:
        raise ProductArchiveClientError(
            "商务管理系统内部服务凭据未配置",
            503,
            "PRODUCT_ARCHIVE_INTERNAL_CREDENTIALS_MISSING",
        )
    query = urllib.parse.urlencode({
        key: value
        for key, value in (params or {}).items()
        if value is not None and value != ""
    })
    request_url = f"{url.rstrip('/')}/{('?' + query) if query else ''}"
    internal_service = (
        os.getenv("PRODUCT_ARCHIVE_INTERNAL_SERVICE_NAME", "production-order-new-backend").strip()
        or "production-order-new-backend"
    )
    request = urllib.request.Request(
        request_url,
        method="GET",
        headers={
            "Accept": "application/json",
            "X-Internal-Service": internal_service,
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": str(request_id or "").strip()[:64] or uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            payload = _error_payload(response.read())
    except urllib.error.HTTPError as exc:
        payload = _error_payload(exc.read())
        status_code = exc.code if exc.code in {400, 401, 403, 404, 422} else 503
        raise ProductArchiveClientError(
            str(payload.get("error") or payload.get("message") or "产品库拒绝了请求"),
            status_code,
            str(payload.get("code") or "PRODUCT_ARCHIVE_SERVICE_REJECTED"),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductArchiveClientError(
            "产品库暂时不可用",
            503,
            "PRODUCT_ARCHIVE_SERVICE_UNAVAILABLE",
        ) from exc
    return payload


def fetch_product_catalog(params: dict | None = None, *, request_id: str = "") -> dict:
    requested = dict(params or {})
    local_filter_keys = {"productDomain", "name", "model", "kingdeeCode", "lifecycle"}
    has_local_filters = any(str(requested.get(key) or "").strip() for key in local_filter_keys)
    if not has_local_filters:
        return _normalize_catalog_payload(_fetch_product_archive_payload(
            _catalog_products_url(),
            requested,
            request_id=request_id,
        ))

    raw_items, source_payload = _fetch_all_catalog_snapshot(requested, request_id=request_id)
    items = [_normalize_catalog_item(item) for item in raw_items]
    items = [item for item in items if not item["isEliminated"]]
    product_domains = _catalog_product_domains(source_payload, items)

    product_domain = str(requested.get("productDomain") or "").strip().casefold()
    product_name = str(requested.get("name") or "").strip().casefold()
    product_model = str(requested.get("model") or "").strip().casefold()
    kingdee_code = str(requested.get("kingdeeCode") or "").strip().casefold()
    lifecycle = str(requested.get("lifecycle") or "").strip()
    items = [
        item for item in items
        if (not product_domain or str(item.get("productDomain") or "").strip().casefold() == product_domain)
        and (not product_name or product_name in str(item.get("label") or "").casefold())
        and (not product_model or product_model in str(item.get("model") or "").casefold())
        and (not kingdee_code or kingdee_code in str(item.get("kingdeeCode") or "").casefold())
        and _catalog_lifecycle_matches(item, lifecycle)
    ]

    categories_a = sorted({str(item.get("categoryA") or "").strip() for item in items if str(item.get("categoryA") or "").strip()})
    selected_category_a = str(requested.get("categoryA") or "").strip()
    categories_b = sorted({
        str(item.get("categoryB") or "").strip()
        for item in items
        if str(item.get("categoryB") or "").strip()
        and (not selected_category_a or str(item.get("categoryA") or "").strip() == selected_category_a)
    })
    selected_category_b = str(requested.get("categoryB") or "").strip()
    if selected_category_a:
        items = [item for item in items if str(item.get("categoryA") or "").strip() == selected_category_a]
    if selected_category_b:
        items = [item for item in items if str(item.get("categoryB") or "").strip() == selected_category_b]

    page = _positive_int(requested.get("page"), 1, 100000)
    page_size = _positive_int(requested.get("pageSize"), 20, 200)
    total = len(items)
    start = (page - 1) * page_size
    result = {
        key: value
        for key, value in source_payload.items()
        if key not in {"items", "total", "page", "pageSize", "categoriesA", "categoriesB", "productDomains"}
    }
    result.update({
        "ok": True,
        "items": items[start:start + page_size],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "categoriesA": categories_a,
        "categoriesB": categories_b,
        "productDomains": product_domains,
    })
    return result


def _positive_int(value, default: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(1, min(parsed, maximum))


def _normalized_catalog_product_id(item: dict) -> int:
    try:
        product_id = int(item.get("productId") or item.get("id"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ProductArchiveClientError(
            "产品库缺少稳定产品编号",
            503,
            "PRODUCT_ARCHIVE_INVALID_RESPONSE",
        ) from exc
    if product_id <= 0:
        raise ProductArchiveClientError(
            "产品库包含无效产品编号",
            503,
            "PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )
    return product_id


def _catalog_number(value) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _catalog_optional_number(value) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _catalog_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "on"}


def _normalize_catalog_item(item: dict) -> dict:
    if not isinstance(item, dict):
        raise ProductArchiveClientError(
            "产品库包含无效产品数据",
            503,
            "PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )
    product_id = _normalized_catalog_product_id(item)
    eliminated_by_state = any(
        str(item.get(key) or "").strip() in CATALOG_ELIMINATED_STATES
        for key in ("status", "statusLabel", "status_label", "lifecycle")
    )
    if "isEliminated" in item:
        is_eliminated = _catalog_bool(item.get("isEliminated"))
    elif "is_eliminated" in item:
        is_eliminated = _catalog_bool(item.get("is_eliminated"))
    elif "is_active" in item:
        is_eliminated = not _catalog_bool(item.get("is_active"))
    else:
        is_eliminated = False
    is_eliminated = is_eliminated or eliminated_by_state
    has_image = bool(
        item.get("has_image")
        or item.get("hasImage")
        or item.get("productThumb")
        or item.get("product_images")
    )
    result = dict(item)
    result.update({
        "productId": product_id,
        "kingdeeCode": str(item.get("kingdeeCode") or item.get("productCode") or item.get("code") or "").strip(),
        "label": str(item.get("label") or item.get("name") or item.get("productName") or "").strip(),
        "brand": str(item.get("brand") or item.get("product_brand") or "").strip(),
        "model": str(item.get("model") or item.get("product_model") or item.get("spec_text") or item.get("specification") or "").strip(),
        "abbr": str(item.get("abbr") or item.get("shortName") or item.get("short_name") or "").strip(),
        "productDomain": str(item.get("productDomain") or item.get("product_domain") or "").strip(),
        "categoryA": str(item.get("categoryA") or item.get("category_a") or "").strip(),
        "categoryB": str(item.get("categoryB") or item.get("category_b") or "").strip(),
        "quantityUnit": str(item.get("quantityUnit") or item.get("quantity_unit") or item.get("unit") or "").strip(),
        "unitPrice": _catalog_number(item.get("unitPrice") if item.get("unitPrice") is not None else item.get("unit_price")),
        "salespersonPrice": _catalog_optional_number(
            item.get("salespersonPrice")
            if item.get("salespersonPrice") is not None
            else item.get("salesperson_price")
        ),
        "isEliminated": is_eliminated,
        "lifecycle": str(item.get("lifecycle") or ("淘汰产品" if is_eliminated else "成熟产品")).strip(),
        "productThumb": (
            f"/api/production-order-new/product-catalog/{product_id}/image?variant=thumbnail"
            if has_image else ""
        ),
    })
    return result


def _catalog_product_domains(payload: dict, items: list[dict]) -> list[str]:
    result = []
    seen = set()
    candidates = payload.get("productDomains") if isinstance(payload.get("productDomains"), list) else []
    category_rows = payload.get("categories") if isinstance(payload.get("categories"), list) else []
    for row in [*candidates, *category_rows, *items]:
        if isinstance(row, dict):
            value = str(row.get("productDomain") or row.get("product_domain") or "").strip()
        else:
            value = str(row or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _normalize_catalog_payload(payload: dict) -> dict:
    if payload.get("ok") is not True or not isinstance(payload.get("items"), list):
        raise ProductArchiveClientError(
            "产品库返回格式错误",
            503,
            "PRODUCT_ARCHIVE_INVALID_RESPONSE",
        )
    normalized_items = [_normalize_catalog_item(item) for item in payload["items"]]
    items = [item for item in normalized_items if not item["isEliminated"]]
    try:
        total = int(payload.get("total") if payload.get("total") is not None else len(normalized_items))
    except (TypeError, ValueError):
        total = len(normalized_items)
    total = max(0, total - (len(normalized_items) - len(items)))
    categories_a = payload.get("categoriesA")
    categories_b = payload.get("categoriesB")
    result = dict(payload)
    result.update({
        "items": items,
        "total": total,
        "page": _positive_int(payload.get("page"), 1, 100000),
        "pageSize": _positive_int(payload.get("pageSize"), 20, 200),
        "categoriesA": [str(value) for value in categories_a if str(value or "").strip()]
        if isinstance(categories_a, list) else [],
        "categoriesB": [str(value) for value in categories_b if str(value or "").strip()]
        if isinstance(categories_b, list) else [],
        "productDomains": _catalog_product_domains(payload, items),
    })
    return result


def _fetch_all_catalog_rows(params: dict, *, request_id: str = "") -> tuple[list[dict], dict]:
    remote_params = {
        "q": str(params.get("q") or "").strip(),
        "excludeEliminated": params.get("excludeEliminated") or "true",
    }
    rows = []
    first_payload = None
    for page in range(1, CATALOG_MAX_PAGES + 1):
        payload = _fetch_product_archive_payload(
            _catalog_products_url(),
            {**remote_params, "page": page, "pageSize": CATALOG_REMOTE_PAGE_SIZE},
            request_id=request_id,
        )
        if payload.get("ok") is not True or not isinstance(payload.get("items"), list):
            raise ProductArchiveClientError(
                "产品库返回格式错误",
                503,
                "PRODUCT_ARCHIVE_INVALID_RESPONSE",
            )
        if first_payload is None:
            first_payload = payload
        page_rows = payload["items"]
        rows.extend(page_rows)
        try:
            total = int(payload.get("total") or 0)
        except (TypeError, ValueError):
            total = 0
        if not page_rows or (total and len(rows) >= total) or len(page_rows) < CATALOG_REMOTE_PAGE_SIZE:
            return rows, first_payload
    raise ProductArchiveClientError(
        "产品库数据量超过筛选上限",
        503,
        "PRODUCT_ARCHIVE_CATALOG_TOO_LARGE",
    )


def _catalog_snapshot_cache_key(params: dict) -> str:
    identity = json.dumps({
        "baseUrl": _catalog_products_url(),
        "q": str(params.get("q") or "").strip(),
        "excludeEliminated": str(params.get("excludeEliminated") or "true").strip().casefold(),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"production-order-new:product-catalog:v1:{sha256(identity.encode('utf-8')).hexdigest()}"


def _valid_catalog_snapshot(value) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("items"), list)
        and all(isinstance(item, dict) for item in value["items"])
        and isinstance(value.get("sourcePayload"), dict)
    )


def _fetch_all_catalog_snapshot(params: dict, *, request_id: str = "") -> tuple[list[dict], dict]:
    cache_key = _catalog_snapshot_cache_key(params)
    try:
        snapshot = cache.get(cache_key)
    except Exception:
        snapshot = None
    if _valid_catalog_snapshot(snapshot):
        return snapshot["items"], snapshot["sourcePayload"]

    items, source_payload = _fetch_all_catalog_rows(params, request_id=request_id)
    snapshot = {"items": items, "sourcePayload": source_payload}
    try:
        cache.set(cache_key, snapshot, timeout=_catalog_cache_ttl_seconds())
    except Exception:
        pass
    return items, source_payload


def _catalog_lifecycle_matches(item: dict, requested_lifecycle: str) -> bool:
    lifecycle = str(requested_lifecycle or "").strip()
    if not lifecycle:
        return True
    actual = str(item.get("lifecycle") or "").strip()
    if actual:
        return actual == lifecycle
    if lifecycle == "淘汰产品":
        return bool(item.get("isEliminated"))
    if lifecycle == "成熟产品":
        return not bool(item.get("isEliminated"))
    return False


def fetch_product_image(product_id, variant="thumbnail", *, request_id: str = "") -> tuple[bytes, str]:
    try:
        normalized_product_id = int(product_id)
    except (TypeError, ValueError) as exc:
        raise ProductArchiveClientError("产品编号不正确", 400, "INVALID_PRODUCT_ID") from exc
    if normalized_product_id <= 0:
        raise ProductArchiveClientError("产品编号不正确", 400, "INVALID_PRODUCT_ID")
    normalized_variant = str(variant or "thumbnail").strip().lower()
    if normalized_variant not in PRODUCT_IMAGE_VARIANTS:
        raise ProductArchiveClientError("产品图片规格不正确", 400, "INVALID_PRODUCT_IMAGE_VARIANT")
    secret = _internal_secret()
    if not secret:
        raise ProductArchiveClientError(
            "商务管理系统内部服务凭据未配置",
            503,
            "PRODUCT_ARCHIVE_INTERNAL_CREDENTIALS_MISSING",
        )
    image_url = (
        f"{_catalog_products_url()}/{normalized_product_id}/image/"
        f"?{urllib.parse.urlencode({'variant': normalized_variant})}"
    )
    request = urllib.request.Request(
        image_url,
        method="GET",
        headers={
            "Accept": "image/jpeg,image/png,image/webp,image/gif",
            "X-Internal-Service": (
                os.getenv("PRODUCT_ARCHIVE_INTERNAL_SERVICE_NAME", "production-order-new-backend").strip()
                or "production-order-new-backend"
            ),
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": str(request_id or "").strip()[:64] or uuid.uuid4().hex,
        },
    )
    max_bytes = _image_max_bytes()
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            headers = getattr(response, "headers", {})
            content_type = str(headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type not in PRODUCT_IMAGE_CONTENT_TYPES:
                raise ProductArchiveClientError(
                    "产品图片格式不受支持",
                    502,
                    "PRODUCT_ARCHIVE_IMAGE_INVALID_CONTENT_TYPE",
                )
            try:
                content_length = int(headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                content_length = 0
            if content_length > max_bytes:
                raise ProductArchiveClientError(
                    "产品图片超过大小限制",
                    502,
                    "PRODUCT_ARCHIVE_IMAGE_TOO_LARGE",
                )
            raw = response.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        payload = _error_payload(exc.read())
        status_code = exc.code if exc.code in {400, 401, 403, 404, 422} else 503
        raise ProductArchiveClientError(
            str(payload.get("error") or payload.get("message") or "产品图片读取失败"),
            status_code,
            str(payload.get("code") or "PRODUCT_ARCHIVE_IMAGE_REJECTED"),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductArchiveClientError(
            "产品图片暂时不可用",
            503,
            "PRODUCT_ARCHIVE_IMAGE_UNAVAILABLE",
        ) from exc
    if len(raw) > max_bytes:
        raise ProductArchiveClientError(
            "产品图片超过大小限制",
            502,
            "PRODUCT_ARCHIVE_IMAGE_TOO_LARGE",
        )
    return raw, content_type


def _fetch_user_payload(url: str, token: str, *, request_id: str = "") -> dict:
    if not token:
        raise ProductArchiveClientError("缺少当前用户登录凭据", 401, "AUTH_REQUIRED")
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "X-Request-Id": str(request_id or "").strip()[:64] or uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            return _error_payload(response.read())
    except urllib.error.HTTPError as exc:
        payload = _error_payload(exc.read())
        status_code = exc.code if exc.code in {400, 401, 403, 404, 422} else 503
        raise ProductArchiveClientError(
            str(payload.get("error") or payload.get("message") or "产品库拒绝了请求"),
            status_code,
            str(payload.get("code") or "PRODUCT_ARCHIVE_SERVICE_REJECTED"),
        ) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductArchiveClientError(
            "产品库暂时不可用",
            503,
            "PRODUCT_ARCHIVE_SERVICE_UNAVAILABLE",
        ) from exc


def _csv_values(value) -> list[str]:
    result = []
    seen = set()
    for raw_value in str(value or "").replace("，", ",").split(","):
        item = raw_value.strip()
        normalized = item.casefold()
        if not item or normalized in seen:
            continue
        seen.add(normalized)
        result.append(item)
    return result[:100]


def _catalog_item_id(item) -> str:
    try:
        product_id = int(item.get("id"))
    except (AttributeError, TypeError, ValueError):
        return ""
    return str(product_id) if product_id > 0 else ""


def _catalog_item_code(item) -> str:
    return str(item.get("kingdeeCode") or "").strip()


def _fetch_product_boms_via_public_api(
    params: dict | None,
    token: str,
    *,
    request_id: str = "",
) -> dict:
    params = params or {}
    product_ids = []
    for value in _csv_values(params.get("productIds")):
        if value not in product_ids:
            product_ids.append(value)

    code_by_id = {}
    unresolved_codes = _csv_values(params.get("unresolvedKingdeeCodes"))
    if not unresolved_codes and not product_ids:
        unresolved_codes = _csv_values(params.get("kingdeeCodes"))
    for code in unresolved_codes:
        catalog = fetch_product_catalog(
            {"q": code, "page": 1, "pageSize": 20, "excludeEliminated": "false"},
            request_id=request_id,
        )
        exact = next(
            (
                item for item in catalog.get("items", [])
                if _catalog_item_code(item).casefold() == code.casefold()
            ),
            None,
        )
        if exact is None:
            continue
        product_id = _catalog_item_id(exact)
        if not product_id:
            continue
        code_by_id[product_id] = code
        if product_id not in product_ids:
            product_ids.append(product_id)

    items = []
    for product_id in product_ids:
        query = urllib.parse.urlencode({"productId": product_id})
        try:
            response = _fetch_user_payload(
                f"{_public_api_url()}/standard-bom/?{query}",
                token,
                request_id=request_id,
            )
        except ProductArchiveClientError as exc:
            if exc.status_code != 404:
                raise
            continue
        if response.get("ok") is not True:
            raise ProductArchiveClientError(
                "产品库 BOM 返回格式错误",
                503,
                "PRODUCT_ARCHIVE_BOM_INVALID_RESPONSE",
            )
        product = response.get("product") if isinstance(response.get("product"), dict) else {}
        items.append({
            "product": {
                "id": product.get("id") or product_id,
                "kingdeeCode": str(product.get("kingdeeCode") or code_by_id.get(product_id) or "").strip(),
                "name": str(product.get("name") or "").strip(),
                "shortName": str(product.get("shortName") or "").strip(),
                "model": str(product.get("model") or "").strip(),
                "unit": str(product.get("unit") or "").strip(),
            },
            "bom": response.get("item") if isinstance(response.get("item"), dict) else None,
        })
    return {"ok": True, "source": "product-archive", "items": items, "total": len(items)}


def fetch_product_boms(
    params: dict | None = None,
    token: str = "",
    *,
    request_id: str = "",
) -> dict:
    try:
        payload = _fetch_product_archive_payload(
            _bom_url(),
            params,
            request_id=request_id,
        )
    except ProductArchiveClientError as exc:
        if exc.status_code != 404:
            raise
        return _fetch_product_boms_via_public_api(
            params,
            token,
            request_id=request_id,
        )
    if payload.get("ok") is not True or not isinstance(payload.get("items"), list):
        raise ProductArchiveClientError(
            "产品库 BOM 返回格式错误",
            503,
            "PRODUCT_ARCHIVE_BOM_INVALID_RESPONSE",
        )
    return payload
