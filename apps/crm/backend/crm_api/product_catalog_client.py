from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from urllib.parse import quote, urlencode, urljoin

try:
    import redis as redis_lib
except ImportError:  # Keep product selection available without the optional shared cache.
    redis_lib = None


class ProductCatalogError(RuntimeError):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


PRODUCT_IMAGE_VARIANT_MAX_BYTES = {
    "thumbnail": 500 * 1024,
    "preview": 1024 * 1024,
}
PRODUCT_CATALOG_CACHE_PREFIX = "crm:product-catalog:v2"
_PRODUCT_CATALOG_LOCAL_CACHE = {}
_PRODUCT_CATALOG_LOCAL_LOCKS = {}
_PRODUCT_CATALOG_LOCAL_GUARD = threading.Lock()
_PRODUCT_CATALOG_REDIS_CLIENT = None
_PRODUCT_CATALOG_REDIS_RETRY_AT = 0.0


def _base_url() -> str:
    return os.getenv(
        "PRODUCT_ARCHIVE_CATALOG_URL",
        "http://product-archive-backend:8000/api/internal/product-catalog/",
    ).strip().rstrip("/") + "/"


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("PRODUCT_ARCHIVE_CATALOG_TIMEOUT_SECONDS", "8")), 0.5)
    except ValueError:
        return 8.0


def _catalog_cache_ttl_seconds() -> int:
    try:
        return max(30, int(os.getenv("CRM_PRODUCT_CATALOG_CACHE_TTL_SECONDS", "300")))
    except ValueError:
        return 300


def _catalog_redis_client():
    global _PRODUCT_CATALOG_REDIS_CLIENT, _PRODUCT_CATALOG_REDIS_RETRY_AT
    if _PRODUCT_CATALOG_REDIS_CLIENT is not None:
        return _PRODUCT_CATALOG_REDIS_CLIENT
    now = time.time()
    if now < _PRODUCT_CATALOG_REDIS_RETRY_AT:
        return None
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url or redis_lib is None:
        _PRODUCT_CATALOG_REDIS_RETRY_AT = now + 30
        return None
    try:
        client = redis_lib.Redis.from_url(redis_url, socket_connect_timeout=0.08, socket_timeout=0.25)
        client.ping()
        _PRODUCT_CATALOG_REDIS_CLIENT = client
    except Exception:
        _PRODUCT_CATALOG_REDIS_RETRY_AT = now + 30
        _PRODUCT_CATALOG_REDIS_CLIENT = None
    return _PRODUCT_CATALOG_REDIS_CLIENT


def _catalog_cache_key(params: dict) -> str:
    identity = json.dumps(
        {"baseUrl": _base_url(), "params": params},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"{PRODUCT_CATALOG_CACHE_PREFIX}:{sha256(identity.encode('utf-8')).hexdigest()}"


def _catalog_local_cache_get(key: str) -> dict | None:
    with _PRODUCT_CATALOG_LOCAL_GUARD:
        cached = _PRODUCT_CATALOG_LOCAL_CACHE.get(key)
        if not cached:
            return None
        expires_at, items = cached
        if expires_at <= time.time():
            _PRODUCT_CATALOG_LOCAL_CACHE.pop(key, None)
            return None
        return items


def _catalog_local_cache_set(key: str, snapshot: dict) -> None:
    with _PRODUCT_CATALOG_LOCAL_GUARD:
        _PRODUCT_CATALOG_LOCAL_CACHE[key] = (time.time() + _catalog_cache_ttl_seconds(), snapshot)


def _catalog_cache_get(key: str) -> dict | None:
    local_snapshot = _catalog_local_cache_get(key)
    if local_snapshot is not None:
        return local_snapshot
    client = _catalog_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(key)
        if raw is None:
            return None
        snapshot = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else str(raw))
        items = snapshot.get("items") if isinstance(snapshot, dict) else None
        product_domains = snapshot.get("productDomains") if isinstance(snapshot, dict) else None
        if (
            not isinstance(items, list)
            or not all(isinstance(item, dict) for item in items)
            or not isinstance(product_domains, list)
        ):
            return None
        _catalog_local_cache_set(key, snapshot)
        return snapshot
    except Exception:
        return None


def _catalog_cache_set(key: str, snapshot: dict) -> None:
    _catalog_local_cache_set(key, snapshot)
    client = _catalog_redis_client()
    if client is None:
        return
    try:
        client.setex(
            key,
            _catalog_cache_ttl_seconds(),
            json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")),
        )
    except Exception:
        pass


def _catalog_local_lock(key: str):
    with _PRODUCT_CATALOG_LOCAL_GUARD:
        return _PRODUCT_CATALOG_LOCAL_LOCKS.setdefault(key, threading.Lock())


def _request_headers() -> dict[str, str]:
    service_name = os.getenv("SERVICE_NAME", "crm-backend").strip() or "crm-backend"
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise ProductCatalogError("CRM 内部服务凭据未配置")
    return {
        "Accept": "application/json",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
    }


def _error_message(raw_body: bytes) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip()


def _request(path: str, *, params: dict | None = None, max_bytes: int | None = None):
    url = urljoin(_base_url(), str(path or "").lstrip("/"))
    if params:
        query = urlencode({key: value for key, value in params.items() if value not in (None, "")})
        if query:
            url = f"{url}?{query}"
    request = urllib.request.Request(url, method="GET", headers=_request_headers())
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            content_length = response.headers.get("Content-Length")
            if max_bytes is not None:
                try:
                    if content_length is not None and int(content_length) > max_bytes:
                        raise ProductCatalogError("产品图片超过大小限制")
                except (TypeError, ValueError):
                    pass
                try:
                    body = response.read(max_bytes + 1)
                except TypeError:
                    # A few lightweight test/proxy response adapters only
                    # expose read() without the optional size argument.
                    body = response.read()
                if len(body) > max_bytes:
                    raise ProductCatalogError("产品图片超过大小限制")
            else:
                body = response.read()
            return body, str(response.headers.get("Content-Type") or "application/octet-stream")
    except urllib.error.HTTPError as exc:
        message = _error_message(exc.read()) or "产品库拒绝了内部读取请求"
        status_code = exc.code if exc.code in {400, 403, 404} else 503
        raise ProductCatalogError(message, status_code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductCatalogError("当前产品库暂时不可用") from exc


def _request_json(path: str, *, params: dict | None = None) -> dict:
    raw_body, _ = _request(path, params=params)
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProductCatalogError("产品库返回了无效数据") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        message = str(payload.get("error") or "产品库读取失败").strip() if isinstance(payload, dict) else ""
        raise ProductCatalogError(message or "产品库读取失败")
    return payload


def _decimal_float(value) -> float:
    try:
        return float(Decimal(str(value or "0")))
    except (InvalidOperation, TypeError, ValueError):
        return 0.0


def _optional_decimal_float(value) -> float | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return float(number) if number.is_finite() else None


def _crm_product_image_url(product_id: int, variant: str) -> str:
    return (
        f"/api/crm/products/{quote(str(product_id), safe='')}/image"
        f"?variant={quote(str(variant), safe='')}"
    )


def _normalize_product(row: dict) -> dict:
    if not isinstance(row, dict):
        raise ProductCatalogError("产品库包含无效产品数据")
    try:
        product_id = int(row.get("id"))
    except (TypeError, ValueError) as exc:
        raise ProductCatalogError("产品库缺少稳定产品编号") from exc
    if product_id <= 0:
        raise ProductCatalogError("产品库包含无效产品编号")
    has_image = bool(row.get("has_image") or row.get("product_images"))
    is_active = bool(row.get("is_active", True))
    return {
        "productId": product_id,
        "kingdeeCode": str(row.get("kingdeeCode") or "").strip(),
        "label": str(row.get("label") or "").strip(),
        "brand": str(row.get("product_brand") or "").strip(),
        "model": str(row.get("product_model") or "").strip(),
        "abbr": str(row.get("abbr") or "").strip(),
        "productDomain": str(row.get("product_domain") or "").strip(),
        "categoryA": str(row.get("category_a") or "").strip(),
        "categoryB": str(row.get("category_b") or "").strip(),
        "quantityUnit": str(row.get("quantity_unit") or "").strip(),
        "unitPrice": _decimal_float(row.get("unit_price")),
        "salespersonPrice": _optional_decimal_float(row.get("salesperson_price")),
        "isEliminated": not is_active,
        "lifecycle": str(row.get("lifecycle") or ("成熟产品" if is_active else "淘汰产品")).strip(),
        "productThumb": _crm_product_image_url(product_id, "thumbnail") if has_image else "",
        "productPreview": _crm_product_image_url(product_id, "preview") if has_image else "",
    }


def _positive_int(value, default: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(1, min(parsed, maximum))


def _catalog_remote_params(params: dict) -> dict:
    local_keys = {
        "q",
        "productDomain",
        "name",
        "model",
        "kingdeeCode",
        "lifecycle",
        "categoryA",
        "categoryB",
        "page",
        "pageSize",
    }
    return {
        key: value
        for key, value in params.items()
        if key not in local_keys and value not in (None, "")
    }


def _product_domains(payload: dict, items: list[dict]) -> list[str]:
    result = []
    seen = set()
    category_rows = payload.get("categories") if isinstance(payload.get("categories"), list) else []
    for row in [*category_rows, *items]:
        if not isinstance(row, dict):
            continue
        value = str(row.get("product_domain") or row.get("productDomain") or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _fetch_all_catalog_rows(remote_params: dict) -> tuple[list[dict], list[str]]:
    remote_params = {
        key: value
        for key, value in remote_params.items()
        if value not in (None, "")
    }
    remote_page = 1
    page_size = 200
    rows = []
    product_domains = []
    total = None
    while remote_page <= 1000:
        payload = _request_json(
            "products/",
            params={**remote_params, "page": remote_page, "pageSize": page_size},
        )
        page_rows = payload.get("items") if isinstance(payload.get("items"), list) else []
        if remote_page == 1:
            product_domains = _product_domains(payload, page_rows)
        rows.extend(page_rows)
        if total is None:
            try:
                total = max(0, int(payload.get("total") or 0))
            except (TypeError, ValueError):
                total = 0
        if not page_rows or len(rows) >= total or len(page_rows) < page_size:
            break
        remote_page += 1
    return rows, product_domains


def _fetch_all_catalog_snapshot(params: dict) -> dict:
    """Fetch and share normalized products with the archive taxonomy."""
    remote_params = _catalog_remote_params(params)
    cache_key = _catalog_cache_key(remote_params)
    cached = _catalog_cache_get(cache_key)
    if cached is not None:
        return cached

    with _catalog_local_lock(cache_key):
        cached = _catalog_cache_get(cache_key)
        if cached is not None:
            return cached

        client = _catalog_redis_client()
        redis_lock = None
        lock_acquired = False
        if client is not None:
            try:
                redis_lock = client.lock(
                    f"{cache_key}:lock",
                    timeout=max(10, int(_timeout_seconds() * 2)),
                    blocking_timeout=_timeout_seconds() + 1,
                    thread_local=False,
                )
                lock_acquired = bool(redis_lock.acquire(blocking=True))
            except Exception:
                redis_lock = None
                lock_acquired = False

        try:
            if lock_acquired:
                cached = _catalog_cache_get(cache_key)
                if cached is not None:
                    return cached
            rows, product_domains = _fetch_all_catalog_rows(remote_params)
            items = [_normalize_product(row) for row in rows]
            snapshot = {
                "items": items,
                "productDomains": product_domains or _product_domains({}, items),
            }
            _catalog_cache_set(cache_key, snapshot)
            return snapshot
        finally:
            if redis_lock is not None and lock_acquired:
                try:
                    redis_lock.release()
                except Exception:
                    pass


def _catalog_lifecycle_matches(item: dict, value: str) -> bool:
    normalized = str(value or "").strip()
    if not normalized or normalized in {"全部", "__all__"}:
        return True
    lifecycle = str(item.get("lifecycle") or "").strip()
    if lifecycle:
        return lifecycle == normalized
    if normalized == "淘汰产品":
        return bool(item.get("isEliminated"))
    if normalized == "成熟产品":
        return not bool(item.get("isEliminated"))
    return True


def fetch_product_catalog(params: dict | None = None) -> dict:
    requested = dict(params or {})
    local_filter_keys = {"productDomain", "name", "model", "kingdeeCode", "lifecycle"}
    has_local_filters = any(str(requested.get(key) or "").strip() for key in local_filter_keys)
    if not has_local_filters:
        payload = _request_json("products/", params=requested)
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            raise ProductCatalogError("产品库返回的产品列表格式不正确")
        items = [_normalize_product(row) for row in raw_items]
        return {
            "items": items,
            "total": int(payload.get("total") or 0),
            "page": int(payload.get("page") or 1),
            "pageSize": int(payload.get("pageSize") or 20),
            "categoriesA": [str(value) for value in payload.get("categoriesA", []) if str(value or "").strip()],
            "categoriesB": [str(value) for value in payload.get("categoriesB", []) if str(value or "").strip()],
            "productDomains": _product_domains(payload, items),
        }

    snapshot = _fetch_all_catalog_snapshot(requested)
    items = snapshot["items"]
    q = str(requested.get("q") or "").strip().casefold()
    product_domain = str(requested.get("productDomain") or "").strip().casefold()
    name = str(requested.get("name") or "").strip().casefold()
    model = str(requested.get("model") or "").strip().casefold()
    kingdee = str(requested.get("kingdeeCode") or "").strip().casefold()
    items = [
        item for item in items
        if (not q or q in " ".join(str(item.get(key) or "") for key in (
            "label", "abbr", "model", "brand", "kingdeeCode", "productDomain", "categoryA", "categoryB"
        )).casefold())
        and (not product_domain or str(item.get("productDomain") or "").strip().casefold() == product_domain)
        and (not name or name in str(item.get("label") or "").casefold())
        and (not model or model in str(item.get("model") or "").casefold())
        and (not kingdee or kingdee in str(item.get("kingdeeCode") or "").casefold())
        and _catalog_lifecycle_matches(item, requested.get("lifecycle"))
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
    return {
        "items": items[start:start + page_size],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "categoriesA": categories_a,
        "categoriesB": categories_b,
        "productDomains": snapshot["productDomains"],
    }


def fetch_products_by_product_ids(product_archive_ids) -> dict[int, dict]:
    normalized_ids = []
    seen = set()
    for value in product_archive_ids or []:
        try:
            product_archive_id = int(value)
        except (TypeError, ValueError):
            continue
        if not product_archive_id or product_archive_id in seen:
            continue
        seen.add(product_archive_id)
        normalized_ids.append(product_archive_id)

    result = {}
    for start in range(0, len(normalized_ids), 200):
        batch = normalized_ids[start:start + 200]
        payload = fetch_product_catalog({
            "productIds": ",".join(str(value) for value in batch),
            "page": 1,
            "pageSize": 200,
        })
        for item in payload["items"]:
            result[int(item["productId"])] = item
    return result


def fetch_product_image(product_archive_id: int, *, variant: str = "preview") -> tuple[bytes, str]:
    try:
        normalized_id = int(product_archive_id)
    except (TypeError, ValueError) as exc:
        raise ProductCatalogError("产品编号不正确", 400) from exc
    normalized_variant = str(variant or "preview").strip().lower()
    max_bytes = PRODUCT_IMAGE_VARIANT_MAX_BYTES.get(normalized_variant)
    if max_bytes is None:
        raise ProductCatalogError("产品图片规格不正确", 400)
    return _request(
        f"products/{quote(str(normalized_id), safe='')}/image/",
        params={"variant": normalized_variant},
        max_bytes=max_bytes,
    )
