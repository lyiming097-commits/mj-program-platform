from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlparse

try:
    import redis as redis_lib
except ImportError:  # Upstream-only unit tests do not require Redis.
    redis_lib = None


class ProductCatalogError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 503,
        code: str = "PRODUCT_ARCHIVE_UNAVAILABLE",
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


PRODUCT_CATALOG_CACHE_SCHEMA_VERSION = 4
PRODUCT_CATALOG_CACHE_PREFIX = "dev-management:product-catalog:v4"
PRODUCT_CATALOG_SOURCE = "product-archive"
PRODUCT_CATALOG_LEVELS = {"productDomain", "categoryA", "categoryB", "product"}
PRODUCT_CATALOG_GENERATIONS_TO_KEEP = 2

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


def _refresh_deadline_seconds() -> float:
    try:
        return min(
            max(float(os.getenv("DEV_MANAGEMENT_PRODUCT_CATALOG_REFRESH_DEADLINE_SECONDS", "90")), 10),
            105,
        )
    except ValueError:
        return 90.0


def _catalog_cache_ttl_seconds() -> int:
    """Compatibility helper: active generations intentionally have no business TTL."""
    return 0


def _catalog_cache_key() -> str:
    source_hash = sha256(_base_url().encode("utf-8")).hexdigest()[:20]
    return f"{PRODUCT_CATALOG_CACHE_PREFIX}:{source_hash}"


def _key(suffix: str) -> str:
    return f"{_catalog_cache_key()}:{suffix}"


def _generation_key(generation: str, suffix: str) -> str:
    return _key(f"generation:{generation}:{suffix}")


def _generation_keys(generation: str) -> list[str]:
    return [
        _generation_key(generation, "meta"),
        _generation_key(generation, "products"),
        _generation_key(generation, "taxonomy"),
        _generation_key(generation, "domains"),
        _generation_key(generation, "categories-a"),
        _generation_key(generation, "categories-b"),
        _generation_key(generation, "product-buckets"),
        _generation_key(generation, "products-by-id"),
        _generation_key(generation, "search-items"),
        _generation_key(generation, "products-active"),
        _generation_key(generation, "taxonomy-active"),
        _generation_key(generation, "domains-active"),
        _generation_key(generation, "categories-a-active"),
        _generation_key(generation, "categories-b-active"),
        _generation_key(generation, "product-buckets-active"),
        _generation_key(generation, "search-items-active"),
    ]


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
        client = redis_lib.Redis.from_url(
            redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=2,
            decode_responses=True,
        )
        client.ping()
        _PRODUCT_CATALOG_REDIS_CLIENT = client
    except Exception:
        _PRODUCT_CATALOG_REDIS_CLIENT = None
        _PRODUCT_CATALOG_REDIS_RETRY_AT = now + 30
    return _PRODUCT_CATALOG_REDIS_CLIENT


def _mark_redis_unavailable() -> None:
    global _PRODUCT_CATALOG_REDIS_CLIENT, _PRODUCT_CATALOG_REDIS_RETRY_AT
    _PRODUCT_CATALOG_REDIS_CLIENT = None
    _PRODUCT_CATALOG_REDIS_RETRY_AT = time.time() + 30


def _require_redis_client():
    client = _catalog_redis_client()
    if client is None:
        raise ProductCatalogError(
            "产品目录缓存暂时不可用",
            code="PRODUCT_CATALOG_CACHE_UNAVAILABLE",
        )
    return client


def _reset_product_catalog_cache_state() -> None:
    """Reset process-local Redis connection state for deterministic tests."""
    global _PRODUCT_CATALOG_REDIS_CLIENT, _PRODUCT_CATALOG_REDIS_RETRY_AT
    _PRODUCT_CATALOG_REDIS_CLIENT = None
    _PRODUCT_CATALOG_REDIS_RETRY_AT = 0.0


def _json_dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _json_loads(value, fallback=None):
    if value in (None, ""):
        return fallback
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    try:
        return json.loads(str(value))
    except (TypeError, ValueError, UnicodeDecodeError):
        return fallback


def _headers() -> dict[str, str]:
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise ProductCatalogError("产品档案内部服务凭据未配置")
    return {
        "Accept": "application/json",
        "X-Internal-Service": os.getenv("SERVICE_NAME", "dev-management-backend").strip()
        or "dev-management-backend",
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
    }


def _request_json(path: str, params: dict | None = None, *, timeout: float | None = None) -> dict:
    url = urljoin(_base_url(), path.lstrip("/"))
    if params:
        query = urlencode({key: value for key, value in params.items() if value not in (None, "")})
        if query:
            url = f"{url}?{query}"
    request = urllib.request.Request(url, headers=_headers(), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout or _timeout_seconds()) as response:
            body = response.read()
    except (urllib.error.HTTPError, urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise ProductCatalogError("产品档案暂时不可用") from exc
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProductCatalogError("产品档案返回了无效数据") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ProductCatalogError("产品档案读取失败")
    return payload


def _text(value, fallback="") -> str:
    return str(value or "").strip() or fallback


def _sort_order(value) -> int:
    try:
        return min(max(int(value), 0), 1_000_000)
    except (TypeError, ValueError):
        return 1_000_000


def _active(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "on", "active", "有效", "在售"}


def _row_value(row: dict, *keys):
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return value
    return None


def _has_cover_image(row: dict) -> bool:
    urls = []
    for key in ("product_images", "product_image_previews"):
        values = row.get(key)
        if isinstance(values, list):
            urls.extend(value for value in values if isinstance(value, str))
    for value in urls:
        try:
            slot = parse_qs(urlparse(value).query).get("slot", [])
        except (TypeError, ValueError):
            continue
        if any(str(item).strip().casefold() == "cover" for item in slot):
            return True
    return False


def _normalize_product(row) -> dict:
    if not isinstance(row, dict):
        raise ProductCatalogError("产品档案包含无效产品数据")
    try:
        product_id = int(row.get("id"))
    except (TypeError, ValueError) as exc:
        raise ProductCatalogError("产品档案缺少稳定产品编号") from exc
    if product_id <= 0:
        raise ProductCatalogError("产品档案包含无效产品编号")
    name = _text(row.get("label"))
    if not name:
        raise ProductCatalogError("产品档案包含无名称产品")
    return {
        "productArchiveId": product_id,
        "kingdeeCode": _text(row.get("kingdeeCode")),
        "name": name,
        "abbr": _text(row.get("abbr")),
        "brand": _text(row.get("product_brand")),
        "model": _text(row.get("product_model")),
        "hasCoverImage": _has_cover_image(row),
        "productDomain": _text(row.get("product_domain"), "未分类"),
        "categoryA": _text(row.get("category_a"), "未分类"),
        "categoryB": _text(row.get("category_b"), "其他"),
        "levelFour": _text(row.get("levelFour")),
        "productDomainSortOrder": _sort_order(row.get("product_domain_sort_order")),
        "categoryASortOrder": _sort_order(row.get("category_a_sort_order")),
        "categoryBSortOrder": _sort_order(row.get("category_b_sort_order")),
        "lifecycle": _text(row.get("lifecycle")),
        "isActive": _active(row.get("is_active")),
    }


def _taxonomy_sort_key(item: dict) -> tuple:
    return (
        item["productDomainSortOrder"],
        item["categoryASortOrder"],
        item["categoryBSortOrder"],
        item["productDomain"],
        item["categoryA"],
        item["categoryB"],
    )


def _normalize_taxonomy(rows) -> list[dict]:
    result = []
    seen = set()
    fourth_paths = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        if "category_c" in row:
            product_domain = _text(row.get("product_domain"), "未分类")
            category_a = _text(row.get("category_b"), "未分类")
            category_b = _text(row.get("category_c"), "其他")
            if category_a == category_b or product_domain == category_a == category_b:
                continue
        else:
            product_domain = _text(row.get("product_domain") or row.get("productDomain"), "未分类")
            category_a = _text(row.get("category_a") or row.get("categoryA"), "未分类")
            category_b = _text(row.get("category_b") or row.get("categoryB"), "其他")
        item = {
            "productDomain": product_domain,
            "categoryA": category_a,
            "categoryB": category_b,
            "productDomainSortOrder": _sort_order(
                _row_value(row, "product_domain_sort_order", "productDomainSortOrder")
            ),
            "categoryASortOrder": _sort_order(
                _row_value(row, "category_a_sort_order", "categoryASortOrder")
            ),
            "categoryBSortOrder": _sort_order(
                _row_value(row, "category_b_sort_order", "categoryBSortOrder")
            ),
        }
        key = (item["productDomain"], item["categoryA"], item["categoryB"])
        leaf = _text(row.get("levelFour"))
        if leaf:
            fourth_paths[(*key, leaf)] = None
        if key not in seen:
            seen.add(key)
            result.append(item)
    return _attach_fourth_paths(sorted(result, key=_taxonomy_sort_key), fourth_paths)


def _fetch_fourth_paths(*, deadline=None):
    """Read archive nodes, including empty directories, in archive sort order."""
    if deadline is None:
        deadline = time.monotonic() + _refresh_deadline_seconds()
    paths = {}
    total = None
    for page in range(1, 1001):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProductCatalogError("产品档案分类读取超时")
        payload = _request_json("categories/", {"level": 4, "page": page, "pageSize": 200},
                                timeout=min(_timeout_seconds(), remaining))
        rows = payload.get("items")
        page_total = payload.get("total")
        if not isinstance(rows, list) or not isinstance(page_total, int) or page_total < 0:
            raise ProductCatalogError("产品档案分类返回格式不正确")
        if total is not None and total != page_total:
            raise ProductCatalogError("产品档案分类分页数据不一致")
        total = page_total
        for row in rows:
            if not isinstance(row, dict) or row.get("level") != 4:
                raise ProductCatalogError("产品档案四级分类数据不正确")
            path = tuple(_text(row.get(key)) for key in ("productDomain", "levelTwo", "levelThree", "levelFour"))
            if not all(path) or path in paths:
                raise ProductCatalogError("产品档案四级分类路径无效或重复")
            paths[path] = None
        if len(paths) == total:
            return paths.keys()
        if not rows or len(paths) > total:
            break
    raise ProductCatalogError("产品档案分类分页数据不完整")


def _attach_fourth_paths(taxonomy, paths):
    parents = {(row["productDomain"], row["categoryA"], row["categoryB"]): row for row in taxonomy}
    for domain, category_a, category_b, leaf in paths:
        parent = parents.setdefault((domain, category_a, category_b), {
            "productDomain": domain, "categoryA": category_a, "categoryB": category_b,
            "productDomainSortOrder": 0, "categoryASortOrder": 0, "categoryBSortOrder": 0,
        })
        parent.setdefault("levelFourOptions", []).append(leaf)
    return list(parents.values())


def _product_sort_key(item: dict) -> tuple:
    return (*_taxonomy_sort_key(item), item["name"], item["productArchiveId"])


def _fetch_live_product_catalog() -> dict:
    deadline = time.monotonic() + _refresh_deadline_seconds()
    products = []
    product_ids = set()
    taxonomy = []
    expected_total = None
    page = 1
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProductCatalogError("产品档案全量刷新超时")
        payload = _request_json(
            "products/",
            {"page": page, "pageSize": 200},
            timeout=min(_timeout_seconds(), remaining),
        )
        rows = payload.get("items")
        if not isinstance(rows, list):
            raise ProductCatalogError("产品档案返回的产品列表格式不正确")
        if page == 1:
            taxonomy = _normalize_taxonomy(payload.get("categories"))
        for row in rows:
            product = _normalize_product(row)
            if product["productArchiveId"] in product_ids:
                raise ProductCatalogError("产品档案返回了重复产品编号")
            product_ids.add(product["productArchiveId"])
            products.append(product)
        try:
            page_total = max(int(payload.get("total") or 0), 0)
        except (TypeError, ValueError) as exc:
            raise ProductCatalogError("产品档案返回的产品数量不正确") from exc
        if expected_total is None:
            expected_total = page_total
        elif page_total != expected_total:
            raise ProductCatalogError("产品档案分页产品数量不一致")
        if len(products) > expected_total:
            raise ProductCatalogError("产品档案返回的产品数量不一致")
        if len(products) >= expected_total:
            break
        if not rows or page >= 1000:
            raise ProductCatalogError("产品档案分页数据不完整")
        page += 1
    products.sort(key=_product_sort_key)
    if not taxonomy:
        taxonomy = _normalize_taxonomy(products)
    for row in taxonomy:
        row.pop("levelFourOptions", None)
    return {
        "schemaVersion": PRODUCT_CATALOG_CACHE_SCHEMA_VERSION,
        "source": PRODUCT_CATALOG_SOURCE,
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "items": products,
        "taxonomy": _attach_fourth_paths(taxonomy, _fetch_fourth_paths(deadline=deadline)),
        "fourthTaxonomyReady": True,
        "total": len(products),
    }


def _path_token(parts) -> str:
    return sha256(_json_dumps(list(parts)).encode("utf-8")).hexdigest()


def _node_key(level: str, path: list[str], product: dict | None = None) -> str:
    encoded = "/".join(quote(str(part), safe="") for part in path)
    if level == "product" and product is not None:
        product_part = f"{product['productArchiveId']}:{product['name']}"
        encoded = f"{encoded}/{quote(product_part, safe='')}"
    return f"{level}:{encoded}"


def _catalog_indices(snapshot: dict) -> dict:
    products = list(snapshot["items"])
    taxonomy_paths = {
        (row["productDomain"], row["categoryA"], row["categoryB"]): row
        for row in snapshot["taxonomy"]
    }
    for product in products:
        path = (product["productDomain"], product["categoryA"], product["categoryB"])
        taxonomy_paths.setdefault(path, {
            "productDomain": path[0],
            "categoryA": path[1],
            "categoryB": path[2],
            "productDomainSortOrder": product["productDomainSortOrder"],
            "categoryASortOrder": product["categoryASortOrder"],
            "categoryBSortOrder": product["categoryBSortOrder"],
        })
    taxonomy = sorted(taxonomy_paths.values(), key=_taxonomy_sort_key)

    counts = {}
    products_by_path = {}
    for product in products:
        path = (product["productDomain"], product["categoryA"], product["categoryB"])
        counts[path] = counts.get(path, 0) + 1
        products_by_path.setdefault(path, []).append(product)

    domains = {}
    categories_a = {}
    categories_b = {}
    for row in taxonomy:
        domain = row["productDomain"]
        category_a = row["categoryA"]
        category_b = row["categoryB"]
        leaf_count = counts.get((domain, category_a, category_b), 0)
        domain_item = domains.setdefault(domain, {
            "key": _node_key("domain", [domain]),
            "level": "productDomain",
            "label": domain,
            "productDomain": domain,
            "productCount": 0,
            "sortOrder": row["productDomainSortOrder"],
            "productDomainSortOrder": row["productDomainSortOrder"],
            "hasChildren": True,
        })
        category_a_item = categories_a.setdefault((domain, category_a), {
            "key": _node_key("category-a", [domain, category_a]),
            "level": "categoryA",
            "label": category_a,
            "productDomain": domain,
            "categoryA": category_a,
            "productCount": 0,
            "sortOrder": row["categoryASortOrder"],
            "productDomainSortOrder": row["productDomainSortOrder"],
            "categoryASortOrder": row["categoryASortOrder"],
            "hasChildren": True,
        })
        category_b_item = {
            "key": _node_key("category-b", [domain, category_a, category_b]),
            "level": "categoryB",
            "label": category_b,
            "productDomain": domain,
            "categoryA": category_a,
            "categoryB": category_b,
            "productCount": leaf_count,
            "sortOrder": row["categoryBSortOrder"],
            "productDomainSortOrder": row["productDomainSortOrder"],
            "categoryASortOrder": row["categoryASortOrder"],
            "categoryBSortOrder": row["categoryBSortOrder"],
            "hasChildren": leaf_count > 0,
        }
        categories_b.setdefault((domain, category_a), []).append(category_b_item)
        domain_item["productCount"] += leaf_count
        category_a_item["productCount"] += leaf_count

    category_b_buckets = {
        _path_token(path): sorted(items, key=lambda item: (item["sortOrder"], item["label"]))
        for path, items in categories_b.items()
    }
    product_buckets = {
        _path_token(path): sorted(items, key=_product_sort_key)
        for path, items in products_by_path.items()
    }
    search_items = [
        *domains.values(),
        *categories_a.values(),
        *(item for bucket in categories_b.values() for item in bucket),
        *(
            {
                **product,
                "key": _node_key(
                    "product",
                    [product["productDomain"], product["categoryA"], product["categoryB"]],
                    product,
                ),
                "level": "product",
                "label": product["name"],
                "productCount": 1,
                "hasChildren": False,
            }
            for product in products
        ),
    ]
    return {
        "products": products,
        "taxonomy": taxonomy,
        "domains": sorted(domains.values(), key=lambda item: (item["sortOrder"], item["label"])),
        "categoriesA": sorted(
            categories_a.values(),
            key=lambda item: (
                item["productDomainSortOrder"], item["categoryASortOrder"],
                item["productDomain"], item["label"],
            ),
        ),
        "categoriesB": category_b_buckets,
        "productBuckets": product_buckets,
        "productsById": {str(item["productArchiveId"]): item for item in products},
        "searchItems": search_items,
    }


def _validate_indices(indices: dict) -> None:
    products = indices["products"]
    products_by_id = indices["productsById"]
    bucketed_products = [
        product
        for bucket in indices["productBuckets"].values()
        for product in bucket
    ]
    if len(products_by_id) != len(products) or len(bucketed_products) != len(products):
        raise ProductCatalogError("产品目录快照校验失败：产品索引数量不一致")
    expected_ids = {str(product["productArchiveId"]) for product in products}
    bucket_ids = {str(product["productArchiveId"]) for product in bucketed_products}
    if expected_ids != set(products_by_id) or expected_ids != bucket_ids:
        raise ProductCatalogError("产品目录快照校验失败：产品索引关系不一致")
    known_domains = {item["productDomain"] for item in indices["domains"]}
    known_categories_a = {
        (item["productDomain"], item["categoryA"])
        for item in indices["categoriesA"]
    }
    for product in products:
        if product["productDomain"] not in known_domains or (
            product["productDomain"], product["categoryA"]
        ) not in known_categories_a:
            raise ProductCatalogError("产品目录快照校验失败：分类关系不完整")


def _known_generations(client) -> list[str]:
    try:
        raw = client.get(_key("generations"))
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用",
            code="PRODUCT_CATALOG_CACHE_UNAVAILABLE",
        ) from exc
    if raw in (None, ""):
        return []
    values = _json_loads(raw, None)
    if not isinstance(values, list):
        raise ProductCatalogError(
            "产品目录缓存不完整，请获取最新信息",
            code="PRODUCT_CATALOG_CACHE_INVALID",
        )
    return [str(value) for value in values if str(value).strip()]


def _active_generation(client, requested: str = "") -> str:
    try:
        active = str(client.get(_key("active")) or "").strip()
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用",
            code="PRODUCT_CATALOG_CACHE_UNAVAILABLE",
        ) from exc
    generation = str(requested or active).strip()
    if not generation:
        raise ProductCatalogError(
            "产品目录缓存尚未生成，请获取最新信息",
            code="PRODUCT_CATALOG_CACHE_EMPTY",
        )
    if requested and generation not in _known_generations(client):
        raise ProductCatalogError(
            "当前产品目录版本已更新，请重新加载目录",
            status_code=409,
            code="PRODUCT_CATALOG_GENERATION_EXPIRED",
        )
    return generation


def _read_json_key(client, key: str, *, empty=None):
    try:
        raw = client.get(key)
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用", code="PRODUCT_CATALOG_CACHE_UNAVAILABLE"
        ) from exc
    value = _json_loads(raw, None)
    if value is None:
        if empty is not None:
            return empty
        raise ProductCatalogError(
            "产品目录缓存不完整，请获取最新信息", code="PRODUCT_CATALOG_CACHE_INVALID"
        )
    return value


def _read_hash_json(client, key: str, field: str, *, empty):
    try:
        raw = client.hget(key, field)
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用", code="PRODUCT_CATALOG_CACHE_UNAVAILABLE"
        ) from exc
    return _json_loads(raw, empty)


def _refresh_status(client, meta: dict | None = None) -> dict:
    try:
        status = _json_loads(client.get(_key("refresh-status")), {})
    except Exception:
        status = {}
    if not isinstance(status, dict):
        status = {}
    fetched_at = str((meta or {}).get("fetchedAt") or "")
    return {
        "status": str(status.get("status") or ("ready" if fetched_at else "idle")),
        "lastAttemptAt": str(status.get("lastAttemptAt") or ""),
        "lastSuccessAt": str(status.get("lastSuccessAt") or fetched_at),
        "lastError": str(status.get("lastError") or ""),
    }


def _catalog_meta(client, generation: str) -> dict:
    meta = _read_json_key(client, _generation_key(generation, "meta"))
    if not isinstance(meta, dict) or meta.get("schemaVersion") != PRODUCT_CATALOG_CACHE_SCHEMA_VERSION:
        raise ProductCatalogError(
            "产品目录缓存版本无效，请获取最新信息", code="PRODUCT_CATALOG_CACHE_INVALID"
        )
    return {
        "generation": generation,
        "source": str(meta.get("source") or PRODUCT_CATALOG_SOURCE),
        "fetchedAt": str(meta.get("fetchedAt") or ""),
        "total": int(meta.get("total") or 0),
        "refreshStatus": _refresh_status(client, meta),
        "fourthTaxonomyReady": meta.get("fourthTaxonomyReady") is True,
    }


def _set_refresh_status(client, *, status: str, attempted_at: str, error: str = "", success_at: str = ""):
    previous = _refresh_status(client)
    payload = {
        "status": status,
        "lastAttemptAt": attempted_at,
        "lastSuccessAt": success_at or previous.get("lastSuccessAt") or "",
        "lastError": str(error or "")[:500],
    }
    client.set(_key("refresh-status"), _json_dumps(payload))
    return payload


def _publish_generation(client, generation, meta):
    previous_generations = _known_generations(client)
    next_generations = [generation] + [item for item in previous_generations if item != generation]
    keep = next_generations[:PRODUCT_CATALOG_GENERATIONS_TO_KEEP]
    pipeline = client.pipeline(transaction=True)
    pipeline.set(_key("generations"), _json_dumps(keep))
    pipeline.set(_key("active"), generation)
    pipeline.set(_key("refresh-status"), _json_dumps({
        "status": "ready", "lastAttemptAt": meta["fetchedAt"],
        "lastSuccessAt": meta["fetchedAt"], "lastError": "",
    }))
    pipeline.execute()
    # Keep pending work until both the database commit and publication succeed.
    client.delete(_key("pending-ownership-generation"))
    for old_generation in (item for item in next_generations if item not in keep):
        try:
            client.delete(*_generation_keys(old_generation))
        except Exception:
            break
    return {**meta, "generation": generation, "refreshStatus": _refresh_status(client, meta)}


def _finish_ownership_generation(client, generation, synchronize):
    if synchronize is None:
        raise ProductCatalogError("产品归属同步尚未完成，请通过目录刷新入口重试")
    meta = _read_json_key(client, _generation_key(generation, "meta"))
    products = _read_json_key(client, _generation_key(generation, "products"))
    taxonomy = _read_json_key(client, _generation_key(generation, "taxonomy"))
    if not isinstance(products, list) or len(products) != meta.get("total"):
        raise ProductCatalogError("待同步产品目录不完整，不能覆盖最后有效归属")
    try:
        synchronize({**meta, "generation": generation, "items": products, "taxonomy": taxonomy})
    except Exception as exc:
        raise ProductCatalogError(
            "产品归属同步失败，请重试；上一次有效目录仍可使用",
            code="PRODUCT_OWNERSHIP_SYNC_FAILED",
        ) from exc
    return _publish_generation(client, generation, meta)


def _write_generation(client, snapshot: dict, *, synchronize=None) -> dict:
    generation = uuid.uuid4().hex
    indices = _catalog_indices(snapshot)
    active_items = [item for item in snapshot["items"] if item.get("isActive") is True]
    active_indices = _catalog_indices({
        **snapshot,
        "items": active_items,
        "taxonomy": _normalize_taxonomy(active_items),
        "total": len(active_items),
    })
    _validate_indices(indices)
    _validate_indices(active_indices)
    meta = {
        "schemaVersion": PRODUCT_CATALOG_CACHE_SCHEMA_VERSION,
        "source": PRODUCT_CATALOG_SOURCE,
        "fetchedAt": snapshot["fetchedAt"],
        "total": len(indices["products"]),
        "fourthTaxonomyReady": snapshot.get("fourthTaxonomyReady") is True,
    }
    pipeline = client.pipeline(transaction=True)
    pipeline.set(_generation_key(generation, "meta"), _json_dumps(meta))
    pipeline.set(_generation_key(generation, "products"), _json_dumps(indices["products"]))
    pipeline.set(_generation_key(generation, "taxonomy"), _json_dumps(indices["taxonomy"]))
    pipeline.set(_generation_key(generation, "domains"), _json_dumps(indices["domains"]))
    pipeline.set(_generation_key(generation, "categories-a"), _json_dumps(indices["categoriesA"]))
    pipeline.set(_generation_key(generation, "search-items"), _json_dumps(indices["searchItems"]))
    pipeline.set(_generation_key(generation, "products-active"), _json_dumps(active_indices["products"]))
    pipeline.set(_generation_key(generation, "taxonomy-active"), _json_dumps(active_indices["taxonomy"]))
    pipeline.set(_generation_key(generation, "domains-active"), _json_dumps(active_indices["domains"]))
    pipeline.set(_generation_key(generation, "categories-a-active"), _json_dumps(active_indices["categoriesA"]))
    pipeline.set(_generation_key(generation, "search-items-active"), _json_dumps(active_indices["searchItems"]))
    if indices["categoriesB"]:
        pipeline.hset(
            _generation_key(generation, "categories-b"),
            mapping={key: _json_dumps(value) for key, value in indices["categoriesB"].items()},
        )
    if indices["productBuckets"]:
        pipeline.hset(
            _generation_key(generation, "product-buckets"),
            mapping={key: _json_dumps(value) for key, value in indices["productBuckets"].items()},
        )
    if indices["productsById"]:
        pipeline.hset(
            _generation_key(generation, "products-by-id"),
            mapping={key: _json_dumps(value) for key, value in indices["productsById"].items()},
        )
    if active_indices["categoriesB"]:
        pipeline.hset(
            _generation_key(generation, "categories-b-active"),
            mapping={key: _json_dumps(value) for key, value in active_indices["categoriesB"].items()},
        )
    if active_indices["productBuckets"]:
        pipeline.hset(
            _generation_key(generation, "product-buckets-active"),
            mapping={key: _json_dumps(value) for key, value in active_indices["productBuckets"].items()},
        )
    if synchronize is not None:
        pipeline.set(_key("pending-ownership-generation"), generation)
    pipeline.execute()
    if synchronize is not None:
        return _finish_ownership_generation(client, generation, synchronize)
    return _publish_generation(client, generation, meta)


def refresh_product_catalog(*, synchronize=None) -> dict:
    client = _require_redis_client()
    attempted_at = datetime.now(timezone.utc).isoformat()
    try:
        initial_generation = str(client.get(_key("active")) or "")
        initial_status = _refresh_status(client)
        initial_attempt = initial_status.get("lastAttemptAt", "")
        joined_running_refresh = initial_status.get("status") == "refreshing"
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用", code="PRODUCT_CATALOG_CACHE_UNAVAILABLE"
        ) from exc
    lock = client.lock(
        _key("refresh-lock"), timeout=120, blocking_timeout=105, thread_local=False
    )
    acquired = False
    try:
        acquired = bool(lock.acquire(blocking=True))
        if not acquired:
            raise ProductCatalogError(
                "产品目录刷新等待超时", code="PRODUCT_CATALOG_REFRESH_TIMEOUT"
            )
        pending_generation = str(client.get(_key("pending-ownership-generation")) or "")
        if pending_generation:
            # Do not fetch a newer (possibly already deleted) product until the
            # last complete snapshot has been durably copied to the requirements.
            try:
                return _finish_ownership_generation(client, pending_generation, synchronize)
            except Exception as exc:
                _set_refresh_status(client, status="failed", attempted_at=attempted_at, error=str(exc))
                raise
        current_generation = str(client.get(_key("active")) or "")
        if current_generation and current_generation != initial_generation:
            return _catalog_meta(client, current_generation)
        current_status = _refresh_status(client)
        if (
            current_status.get("lastAttemptAt")
            and (
                current_status.get("lastAttemptAt") != initial_attempt
                or joined_running_refresh
            )
        ):
            if current_status.get("status") == "failed":
                raise ProductCatalogError(
                    current_status.get("lastError") or "产品档案刷新失败"
                )
            if current_generation:
                return _catalog_meta(client, current_generation)
        _set_refresh_status(client, status="refreshing", attempted_at=attempted_at)
        try:
            return _write_generation(client, _fetch_live_product_catalog(), synchronize=synchronize)
        except Exception as exc:
            message = str(exc) or "产品档案刷新失败"
            try:
                _set_refresh_status(client, status="failed", attempted_at=attempted_at, error=message)
            except Exception:
                pass
            if isinstance(exc, ProductCatalogError):
                raise
            raise ProductCatalogError("产品档案刷新失败") from exc
    except ProductCatalogError:
        raise
    except Exception as exc:
        _mark_redis_unavailable()
        raise ProductCatalogError(
            "产品目录缓存暂时不可用", code="PRODUCT_CATALOG_CACHE_UNAVAILABLE"
        ) from exc
    finally:
        if acquired:
            try:
                lock.release()
            except Exception:
                pass


def _fetch_product_catalog_snapshot(force_refresh: bool = False, *, generation: str = "") -> dict:
    # force_refresh is ignored deliberately: GET paths must never call Product Archive.
    _ = force_refresh
    client = _require_redis_client()
    current = _active_generation(client, generation)
    meta = _catalog_meta(client, current)
    products = _read_json_key(client, _generation_key(current, "products"), empty=[])
    taxonomy = _read_json_key(client, _generation_key(current, "taxonomy"), empty=[])
    if not isinstance(products, list) or not isinstance(taxonomy, list) or len(products) != meta["total"]:
        raise ProductCatalogError(
            "产品目录缓存不完整，请获取最新信息", code="PRODUCT_CATALOG_CACHE_INVALID"
        )
    return {
        "schemaVersion": PRODUCT_CATALOG_CACHE_SCHEMA_VERSION,
        **meta,
        "items": products,
        "taxonomy": taxonomy,
    }


def product_catalog_meta() -> dict:
    client = _require_redis_client()
    current = _active_generation(client)
    meta = _catalog_meta(client, current)
    return {
        key: meta[key]
        for key in ("source", "generation", "fetchedAt", "refreshStatus")
    }


def _scope_snapshot(snapshot: dict, allowed_product_ids: set[int] | None) -> dict:
    if allowed_product_ids is None:
        return snapshot
    allowed = {int(value) for value in allowed_product_ids}
    items = [
        item for item in snapshot["items"]
        if int(item["productArchiveId"]) in allowed
    ]
    return {
        **snapshot,
        "items": items,
        "taxonomy": _normalize_taxonomy(items),
        "total": len(items),
    }


def _query_binary_flag(value, *, name: str, default: bool = False) -> bool:
    if value is None:
        return default
    normalized = _text(value)
    if normalized == "0":
        return False
    if normalized == "1":
        return True
    raise ProductCatalogError(
        f"{name} 仅支持 0 或 1",
        status_code=400,
        code="INVALID_PRODUCT_CATALOG_QUERY",
    )


def _filter_active_snapshot(snapshot: dict, *, active_only: bool) -> dict:
    if not active_only:
        return snapshot
    items = [item for item in snapshot["items"] if item.get("isActive") is True]
    return {
        **snapshot,
        "items": items,
        "taxonomy": _normalize_taxonomy(items),
        "total": len(items),
    }


def fetch_product_catalog(
    force_refresh: bool = False,
    *,
    allowed_product_ids: set[int] | None = None,
    generation: str = "",
) -> dict:
    return _scope_snapshot(
        _fetch_product_catalog_snapshot(force_refresh=force_refresh, generation=generation),
        allowed_product_ids,
    )


def product_catalog_activity_map(*, generation: str = "") -> dict[int, bool]:
    """Return known product activity; missing IDs remain intentionally unknown."""
    snapshot = _fetch_product_catalog_snapshot(generation=generation)
    return {
        int(item["productArchiveId"]): item.get("isActive") is True
        for item in snapshot["items"]
    }


def _query_positive_int(value, *, name: str, default: int, maximum: int | None = None) -> int:
    if value in (None, ""):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ProductCatalogError(
            f"{name} 必须是正整数", status_code=400, code="INVALID_PRODUCT_CATALOG_QUERY"
        ) from exc
    if parsed <= 0 or (maximum is not None and parsed > maximum):
        limit = f"且不能超过 {maximum}" if maximum is not None else ""
        raise ProductCatalogError(
            f"{name} 必须是正整数{limit}", status_code=400, code="INVALID_PRODUCT_CATALOG_QUERY"
        )
    return parsed


def _search_text(item: dict) -> str:
    return " ".join((
        _text(item.get("productDomain")), _text(item.get("categoryA")),
        _text(item.get("categoryB")), _text(item.get("name")),
        _text(item.get("abbr")), _text(item.get("brand")),
        _text(item.get("model")), _text(item.get("kingdeeCode")),
        _text(item.get("lifecycle")),
    )).casefold()


def query_product_catalog(
    params: dict | None = None,
    *,
    force_refresh: bool = False,
    allowed_product_ids: set[int] | None = None,
) -> dict:
    requested = dict(params or {})
    product_domain = _text(requested.get("productDomain"))
    category_a = _text(requested.get("categoryA"))
    category_b = _text(requested.get("categoryB"))
    level_four = _text(requested.get("levelFour"))
    query = _text(requested.get("q")).casefold()
    active_only = _query_binary_flag(requested.get("activeOnly"), name="activeOnly")
    if category_a and not product_domain:
        raise ProductCatalogError(
            "选择二级分类前必须先选择产品域",
            status_code=400,
            code="INVALID_PRODUCT_CATALOG_QUERY",
        )
    if category_b and (not product_domain or not category_a):
        raise ProductCatalogError(
            "选择产品分类前必须先选择产品域和二级分类",
            status_code=400,
            code="INVALID_PRODUCT_CATALOG_QUERY",
        )
    if level_four and not category_b:
        raise ProductCatalogError("选择四级分类前必须先选择完整上级分类", status_code=400, code="INVALID_PRODUCT_CATALOG_QUERY")
    page = _query_positive_int(requested.get("page"), name="page", default=1)
    page_size = _query_positive_int(requested.get("pageSize"), name="pageSize", default=50, maximum=100)
    snapshot = _filter_active_snapshot(
        _scope_snapshot(
            _fetch_product_catalog_snapshot(force_refresh=force_refresh),
            allowed_product_ids,
        ),
        active_only=active_only,
    )
    items = [
        item for item in snapshot["items"]
        if (not product_domain or item["productDomain"] == product_domain)
        and (not category_a or item["categoryA"] == category_a)
        and (not category_b or item["categoryB"] == category_b)
        and (not level_four or item.get("levelFour") == level_four)
        and (not query or query in _search_text(item))
    ]
    total = len(items)
    start = (page - 1) * page_size
    return {
        **{key: snapshot[key] for key in ("generation", "source", "fetchedAt", "refreshStatus")},
        "items": items[start:start + page_size],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": (total + page_size - 1) // page_size if total else 0,
    }


def product_catalog_taxonomy(
    *,
    force_refresh: bool = False,
    allowed_product_ids: set[int] | None = None,
    active_only=None,
    proposal_scopes=False,
) -> dict:
    active_only_requested = _query_binary_flag(active_only, name="activeOnly")
    snapshot = _filter_active_snapshot(
        _scope_snapshot(
            _fetch_product_catalog_snapshot(force_refresh=force_refresh),
            allowed_product_ids,
        ),
        active_only=active_only_requested,
    )
    counts = {}
    for product in snapshot["items"]:
        key = (product["productDomain"], product["categoryA"], product["categoryB"])
        counts[key] = counts.get(key, 0) + 1
        if product.get("levelFour"):
            leaf_key = (*key, product["levelFour"])
            counts[leaf_key] = counts.get(leaf_key, 0) + 1
    taxonomy = []
    for row in snapshot["taxonomy"]:
        path = (row["productDomain"], row["categoryA"], row["categoryB"])
        taxonomy.append({**row, "productCount": counts.get(path, 0)})
        if proposal_scopes:
            for leaf in row.get("levelFourOptions", ()):
                taxonomy.append({**dict(zip(("productDomain", "categoryA", "categoryB"), path)),
                                 "levelFour": leaf, "productCount": counts.get((*path, leaf), 0)})
    result = {
        **{key: snapshot[key] for key in ("generation", "source", "fetchedAt", "refreshStatus", "total")},
        "taxonomy": taxonomy,
    }
    if proposal_scopes and snapshot.get("fourthTaxonomyReady"):
        result["productScopeLevels"] = ["productDomain", "categoryA", "categoryB", "levelFour"]
    return result


def query_product_catalog_nodes(
    params: dict | None = None,
    *,
    allowed_product_ids: set[int] | None = None,
) -> dict:
    # QueryDict.get() returns the scalar query value; coercing it with dict()
    # turns every value into a list and makes otherwise valid levels fail.
    requested = params or {}
    level = _text(requested.get("level"))
    if level not in PRODUCT_CATALOG_LEVELS:
        raise ProductCatalogError(
            "level 仅支持 productDomain、categoryA、categoryB 或 product",
            status_code=400,
            code="INVALID_PRODUCT_CATALOG_QUERY",
        )
    product_domain = _text(requested.get("productDomain"))
    category_a = _text(requested.get("categoryA"))
    category_b = _text(requested.get("categoryB"))
    query = _text(requested.get("q")).casefold()
    generation_request = _text(requested.get("generation"))
    active_only = _query_binary_flag(requested.get("activeOnly"), name="activeOnly")
    if level == "categoryB" and (
        bool(product_domain) != bool(category_a) or (not query and not product_domain)
    ):
        raise ProductCatalogError(
            "读取产品分类时必须同时提供产品域和二级分类",
            status_code=400,
            code="INVALID_PRODUCT_CATALOG_QUERY",
        )
    if level == "product" and (
        (any((product_domain, category_a, category_b)) and not all((product_domain, category_a, category_b)))
        or (not query and not all((product_domain, category_a, category_b)))
    ):
        raise ProductCatalogError(
            "读取产品时必须提供完整分类路径",
            status_code=400,
            code="INVALID_PRODUCT_CATALOG_QUERY",
        )

    client = _require_redis_client()
    generation = _active_generation(client, generation_request)
    meta = _catalog_meta(client, generation)
    if allowed_product_ids is not None:
        snapshot = _filter_active_snapshot(
            _scope_snapshot(
                _fetch_product_catalog_snapshot(generation=generation),
                allowed_product_ids,
            ),
            active_only=active_only,
        )
        indices = _catalog_indices(snapshot)
        if query:
            items = [
                item for item in indices["searchItems"]
                if item.get("level") == level and query in _search_text(item)
            ]
        elif level == "productDomain":
            items = indices["domains"]
        elif level == "categoryA":
            items = indices["categoriesA"]
            if product_domain:
                items = [item for item in items if item.get("productDomain") == product_domain]
        elif level == "categoryB":
            items = indices["categoriesB"].get(
                _path_token((product_domain, category_a)),
                [],
            ) if product_domain and category_a else [
                item for bucket in indices["categoriesB"].values() for item in bucket
            ]
        else:
            items = indices["productBuckets"].get(
                _path_token((product_domain, category_a, category_b)),
                [],
            ) if product_domain and category_a and category_b else indices["products"]
        return {
            **meta,
            "total": snapshot["total"],
            "level": level,
            "items": items,
            "count": len(items),
        }
    suffix = "-active" if active_only else ""
    active_products = None
    if active_only:
        active_products = _read_json_key(
            client, _generation_key(generation, "products-active"), empty=[]
        )
        meta = {**meta, "total": len(active_products)}
    if query:
        search_items = _read_json_key(
            client, _generation_key(generation, f"search-items{suffix}"), empty=[]
        )
        items = [
            item for item in search_items
            if item.get("level") == level and query in _search_text(item)
        ]
    elif level == "productDomain":
        items = _read_json_key(client, _generation_key(generation, f"domains{suffix}"), empty=[])
    elif level == "categoryA":
        items = _read_json_key(client, _generation_key(generation, f"categories-a{suffix}"), empty=[])
        if product_domain:
            items = [item for item in items if item.get("productDomain") == product_domain]
    elif level == "categoryB":
        if product_domain and category_a:
            items = _read_hash_json(
                client,
                _generation_key(generation, f"categories-b{suffix}"),
                _path_token((product_domain, category_a)),
                empty=[],
            )
        else:
            taxonomy = _read_json_key(client, _generation_key(generation, f"taxonomy{suffix}"), empty=[])
            products = active_products if active_products is not None else _read_json_key(
                client, _generation_key(generation, "products"), empty=[]
            )
            counts = {}
            for product in products:
                path = (product["productDomain"], product["categoryA"], product["categoryB"])
                counts[path] = counts.get(path, 0) + 1
            items = [{
                "key": _node_key("category-b", [row["productDomain"], row["categoryA"], row["categoryB"]]),
                "level": "categoryB",
                "label": row["categoryB"],
                **row,
                "sortOrder": row["categoryBSortOrder"],
                "productCount": counts.get((row["productDomain"], row["categoryA"], row["categoryB"]), 0),
                "hasChildren": counts.get((row["productDomain"], row["categoryA"], row["categoryB"]), 0) > 0,
            } for row in taxonomy]
    else:
        if product_domain and category_a and category_b:
            items = _read_hash_json(
                client,
                _generation_key(generation, f"product-buckets{suffix}"),
                _path_token((product_domain, category_a, category_b)),
                empty=[],
            )
        else:
            items = active_products if active_products is not None else _read_json_key(
                client, _generation_key(generation, "products"), empty=[]
            )

    return {**meta, "level": level, "items": items, "count": len(items)}


def fetch_product(product_archive_id: int) -> dict | None:
    """Read one product live for write-time validation; this deliberately bypasses Redis."""
    payload = _request_json(
        "products/", {"productIds": str(product_archive_id), "page": 1, "pageSize": 1}
    )
    rows = payload.get("items")
    if not isinstance(rows, list):
        raise ProductCatalogError("产品档案返回的产品列表格式不正确")
    if not rows:
        return None
    normalized_id = int(product_archive_id)
    matches = []
    seen_ids = set()
    for row in rows:
        product = _normalize_product(row)
        if product["productArchiveId"] in seen_ids:
            raise ProductCatalogError("产品档案返回了重复产品编号")
        seen_ids.add(product["productArchiveId"])
        if product["productArchiveId"] == normalized_id:
            matches.append(product)
    return matches[0] if len(matches) == 1 else None


def validated_product_snapshot(product_archive_id, *, allow_inactive: bool = False, include_level_four: bool = False) -> dict:
    """Validate live product identity; feedback may explicitly allow inactive products."""
    from ..shared.exceptions import DomainError

    try:
        normalized_id = int(product_archive_id)
    except (TypeError, ValueError) as exc:
        raise DomainError("请选择产品档案中的产品", code="PRODUCT_ARCHIVE_PRODUCT_REQUIRED") from exc
    if normalized_id <= 0:
        raise DomainError("请选择产品档案中的产品", code="PRODUCT_ARCHIVE_PRODUCT_REQUIRED")
    try:
        product = fetch_product(normalized_id)
    except ProductCatalogError as exc:
        raise DomainError(str(exc), code="PRODUCT_ARCHIVE_UNAVAILABLE", status_code=503) from exc
    if product is None:
        raise DomainError("产品档案中不存在该产品", code="PRODUCT_ARCHIVE_PRODUCT_INVALID")
    if not allow_inactive and not product["isActive"]:
        raise DomainError(
            "该产品已停用或淘汰，请选择有效产品",
            code="PRODUCT_ARCHIVE_PRODUCT_INACTIVE",
            status_code=409,
        )
    return {
        "product_archive_id": product["productArchiveId"],
        "product_domain_name": product["productDomain"],
        "product_category_a_name": product["categoryA"],
        "product_category_b_name": product["categoryB"],
        **({"product_level_four_name": product.get("levelFour", "")} if include_level_four else {}),
        "product_name_snapshot": product["name"],
        "product_kingdee_code_snapshot": product["kingdeeCode"],
    }


def validated_requirement_scope_snapshot(
    scope_level,
    *,
    product_archive_id=None,
    product_domain_name="",
    product_category_a_name="",
    product_category_b_name="",
    product_level_four_name="",
) -> dict:
    """Validate a requirement owner node against the live Product Archive."""
    from ..requirements.models import DevelopmentRequirement
    from ..shared.exceptions import DomainError

    level = str(scope_level or DevelopmentRequirement.SCOPE_PRODUCT).strip()
    from ..requirements.scopes import SCOPE_PATH_FIELDS
    valid_levels = {*SCOPE_PATH_FIELDS, DevelopmentRequirement.SCOPE_PRODUCT}
    if level not in valid_levels:
        raise DomainError("请选择有效的产品归属层级", code="INVALID_REQUIREMENT_PRODUCT_SCOPE")
    if level == DevelopmentRequirement.SCOPE_PRODUCT:
        return {
            "product_scope_level": level,
            **validated_product_snapshot(product_archive_id, include_level_four=True),
        }

    domain = _text(product_domain_name)
    category_a = _text(product_category_a_name)
    category_b = _text(product_category_b_name)
    leaf = _text(product_level_four_name)
    required = {
        DevelopmentRequirement.SCOPE_PRODUCT_DOMAIN: (domain,),
        DevelopmentRequirement.SCOPE_CATEGORY_A: (domain, category_a),
        DevelopmentRequirement.SCOPE_CATEGORY_B: (domain, category_a, category_b),
        DevelopmentRequirement.SCOPE_LEVEL_FOUR: (domain, category_a, category_b, leaf),
    }[level]
    if not all(required):
        raise DomainError("请选择完整的产品目录归属", code="REQUIREMENT_PRODUCT_SCOPE_REQUIRED")

    try:
        if level == DevelopmentRequirement.SCOPE_LEVEL_FOUR:
            matches = required in _fetch_fourth_paths()
        else:
            payload = _request_json("products/", {"page": 1, "pageSize": 1})
            taxonomy = _normalize_taxonomy(payload.get("categories"))
            matches = any(tuple(row[key] for key in ("productDomain", "categoryA", "categoryB"))[:len(required)] == required
                          for row in taxonomy)
    except ProductCatalogError as exc:
        raise DomainError(str(exc), code="PRODUCT_ARCHIVE_UNAVAILABLE", status_code=503) from exc

    if not matches:
        raise DomainError(
            "产品档案中不存在该目录节点",
            code="REQUIREMENT_PRODUCT_SCOPE_INVALID",
            status_code=409,
        )

    return {
        "product_scope_level": level,
        "product_archive_id": None,
        "product_domain_name": domain,
        "product_category_a_name": category_a if level != DevelopmentRequirement.SCOPE_PRODUCT_DOMAIN else "",
        "product_category_b_name": category_b if len(required) >= 3 else "",
        "product_level_four_name": leaf if len(required) == 4 else "",
        "product_name_snapshot": "",
        "product_kingdee_code_snapshot": "",
    }
