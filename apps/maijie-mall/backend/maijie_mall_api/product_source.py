from __future__ import annotations

import json
import hashlib
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from decimal import Decimal, InvalidOperation
import logging
from threading import Lock, Thread

from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .image_quality import PRODUCT_IMAGE_CACHE_VERSION

from .category_utils import clean_category_name
from .models import (
    Category, Product, ProductCatalog, ProductMedia, TempProduct,
    TempProductConversionRequest,
)


class ProductSourceError(RuntimeError):
    pass


PRODUCT_IMAGE_VARIANT_MAX_BYTES = {
    "thumbnail": 500 * 1024,
    "preview": 1024 * 1024,
    "original": 30 * 1024 * 1024,
}
PRODUCT_ASSET_MAX_BYTES = 32 * 1024 * 1024
_PRODUCT_ARCHIVE_IMAGE_PATH = re.compile(r"^/api/product-archive/products/(?P<product_id>\d+)/image/?$")
_PRODUCT_ARCHIVE_FILE_PREFIX = "/files/product_archive/"


_PRODUCT_SYNC_LOCK_ID = 4815162342
_PRODUCT_SYNC_LOCAL_LOCK = Lock()
_PRODUCT_SYNC_BACKGROUND_LOCK = "maijie-mall:product-catalog-refresh"
_PRODUCT_SYNC_ACTIVE_LOCK = "maijie-mall:product-catalog-refresh-active"
_logger = logging.getLogger(__name__)


def _catalog_settings():
    return settings.PRODUCT_ARCHIVE_CATALOG


def _catalog_url(path):
    base_url = str(_catalog_settings().get("BASE_URL") or "").strip().rstrip("/") + "/"
    if not base_url.strip("/"):
        raise ProductSourceError("产品档案内部目录地址未配置")
    return urllib.parse.urljoin(base_url, str(path or "").lstrip("/"))


def _request_headers():
    service_name = str(getattr(settings, "SERVICE_NAME", "") or "maijie-mall-backend").strip()
    secret = str(getattr(settings, "AUTH_SERVICE_INTROSPECTION_SECRET", "") or "").strip()
    if not service_name or not secret:
        raise ProductSourceError("迈杰商城内部服务凭据未配置")
    return {
        "Accept": "application/json",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
    }


def _timeout_seconds():
    try:
        return max(float(_catalog_settings().get("TIMEOUT_SECONDS", 8)), 0.5)
    except (TypeError, ValueError):
        return 8.0


def _first_configured_price(*values):
    return next((value for value in values if value is not None), None)


def _decode_error(raw_body):
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip() if isinstance(payload, dict) else ""


def _request_json(path, *, data=None):
    headers = _request_headers()
    raw = None
    if data is not None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(_catalog_url(path), method="POST" if data is not None else "GET", headers=headers, data=raw)
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        message = _decode_error(exc.read()) or "产品档案拒绝了商品目录请求"
        raise ProductSourceError(f"产品档案目录读取失败：{message}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductSourceError("产品档案内部服务暂时不可用") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProductSourceError("产品档案目录返回了无效数据") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        message = str(payload.get("error") or "产品档案目录返回失败").strip() if isinstance(payload, dict) else ""
        raise ProductSourceError(message or "产品档案目录返回失败")
    return payload


def _rewrite_product_archive_resource(value, owner_product_id, cache_revision=""):
    raw = str(value or "").strip()
    if not raw:
        return raw
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return raw
    path = urllib.parse.unquote(parsed.path or raw)
    image_match = _PRODUCT_ARCHIVE_IMAGE_PATH.match(path)
    if image_match:
        product_id = image_match.group("product_id")
        source_query = urllib.parse.parse_qs(parsed.query)
        slot = str((source_query.get("slot") or ["cover"])[0] or "cover").strip().lower()
        variant = str((source_query.get("variant") or ["thumbnail"])[0] or "thumbnail").strip().lower()
        query = {"slot": slot, "variant": "preview" if variant == "preview" else "thumbnail"}
        if cache_revision:
            query["revision"] = str(cache_revision)
        query["image_quality"] = PRODUCT_IMAGE_CACHE_VERSION
        return f"/api/maijie-mall/product-archive-products/{product_id}/image?{urllib.parse.urlencode(query)}"
    if path.startswith(_PRODUCT_ARCHIVE_FILE_PREFIX):
        relative_path = path[len(_PRODUCT_ARCHIVE_FILE_PREFIX):].strip().lstrip("/")
        if relative_path:
            query = urllib.parse.urlencode({"path": relative_path})
            return f"/api/maijie-mall/product-archive-products/{owner_product_id}/asset?{query}"
    return raw


def _rewrite_product_archive_resources(value, owner_product_id, cache_revision=""):
    if isinstance(value, dict):
        return {
            key: _rewrite_product_archive_resources(item, owner_product_id, cache_revision)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_rewrite_product_archive_resources(item, owner_product_id, cache_revision) for item in value]
    if isinstance(value, str):
        return _rewrite_product_archive_resource(value, owner_product_id, cache_revision)
    return value


def request_product_detail(product_archive_id, *, cache_version="", force_refresh=False):
    try:
        normalized_id = int(product_archive_id)
    except (TypeError, ValueError) as exc:
        raise ProductSourceError("产品档案编号无效") from exc
    if normalized_id <= 0:
        raise ProductSourceError("产品档案编号无效")
    version_digest = hashlib.sha1(str(cache_version or "current").encode("utf-8")).hexdigest()[:16]
    cache_key = f"maijie-mall:product-archive-detail:{PRODUCT_IMAGE_CACHE_VERSION}:{normalized_id}:{version_digest}"
    if not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            return cached
    payload = _request_json(f"products/{normalized_id}/detail/")
    item = payload.get("item")
    if not isinstance(item, dict):
        raise ProductSourceError("产品档案详情返回了无效数据")
    detail = _rewrite_product_archive_resources(item, normalized_id, str(item.get("revision") or "").strip())
    detail["introductionVideoUrl"] = (
        f"/api/maijie-mall/product-archive-products/{normalized_id}/video"
        if isinstance(item.get("introductionVideo"), dict) and item["introductionVideo"].get("fileType") in {"video/mp4", "video/webm"}
        else ""
    )
    cache.set(cache_key, detail, timeout=max(int(_catalog_settings().get("SYNC_INTERVAL_SECONDS", 300)), 60))
    return detail


def request_product_video(product_archive_id, *, method="GET", range_header=""):
    try:
        normalized_id = int(product_archive_id)
    except (TypeError, ValueError) as exc:
        raise ProductSourceError("产品档案编号无效") from exc
    if normalized_id <= 0 or method not in {"GET", "HEAD"}:
        raise ProductSourceError("产品介绍视频请求无效")
    headers = _request_headers()
    if range_header:
        if not re.fullmatch(r"bytes=(?:\d+-\d*|-\d+)", range_header):
            raise ProductSourceError("产品介绍视频范围无效")
        headers["Range"] = range_header
    request = urllib.request.Request(
        _catalog_url(f"products/{normalized_id}/video/"), method=method, headers=headers,
    )
    try:
        response = urllib.request.urlopen(request, timeout=_timeout_seconds())
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 416}:
            response = exc
        else:
            raise ProductSourceError(f"产品介绍视频读取失败：{exc.code}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductSourceError("产品档案内部服务暂时不可用") from exc
    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if response.status not in {404, 416} and content_type not in {"video/mp4", "video/webm"}:
        response.close()
        raise ProductSourceError("产品档案返回了无效的视频")
    return {
        "response": response,
        "status": response.status,
        "content_type": content_type,
        "content_length": response.headers.get("Content-Length"),
        "content_range": response.headers.get("Content-Range"),
    }


def request_product_asset(product_archive_id, relative_path, *, method="GET"):
    try:
        normalized_id = int(product_archive_id)
    except (TypeError, ValueError) as exc:
        raise ProductSourceError("产品档案编号无效") from exc
    clean_path = str(relative_path or "").strip().lstrip("/")
    if normalized_id <= 0 or not clean_path:
        raise ProductSourceError("产品资料路径无效")
    path = f"products/{normalized_id}/asset/?{urllib.parse.urlencode({'relativePath': clean_path})}"
    request = urllib.request.Request(_catalog_url(path), method=method, headers=_request_headers())
    try:
        response = urllib.request.urlopen(request, timeout=_timeout_seconds())
        content_length = response.headers.get("Content-Length")
        try:
            if content_length is not None and int(content_length) > PRODUCT_ASSET_MAX_BYTES:
                response.close()
                raise ProductSourceError("产品资料超过大小限制")
        except (TypeError, ValueError):
            pass
        return {
            "response": response,
            "content_type": response.headers.get("Content-Type") or "application/octet-stream",
            "content_length": content_length,
            "content_disposition": response.headers.get("Content-Disposition") or "",
            "cache_control": response.headers.get("Cache-Control") or "private, max-age=300",
        }
    except urllib.error.HTTPError as exc:
        raise ProductSourceError(f"产品资料读取失败：{exc.code}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductSourceError("产品档案内部服务暂时不可用") from exc


def _decimal_or_none(value):
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _boolean_value(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "y", "是", "有"}


def _category_sort_order(value):
    try:
        return min(max(int(value), 0), 1_000_000)
    except (TypeError, ValueError):
        return 1000


PRODUCT_ATTRIBUTE_VALUES = {"普通产品", "推荐产品", "流量产品", "明星产品"}


def _product_attribute(value):
    normalized = str(value or "").strip()
    return normalized if normalized in PRODUCT_ATTRIBUTE_VALUES else "普通产品"


def _normalize_row(row):
    if not isinstance(row, dict):
        raise ProductSourceError("产品档案目录包含无效产品数据")
    try:
        product_archive_id = int(row.get("id"))
    except (TypeError, ValueError) as exc:
        raise ProductSourceError("产品档案目录缺少稳定产品编号") from exc
    if product_archive_id <= 0:
        raise ProductSourceError("产品档案目录包含无效产品编号")
    archive_updated_at = row.get("archive_updated_at")
    if isinstance(archive_updated_at, str):
        archive_updated_at = parse_datetime(archive_updated_at)
    if "categoryPath" in row:
        # Legacy filter fields contain display placeholders for empty levels.
        # The explicit path preserves products assigned directly to a parent.
        raw_path = row["categoryPath"]
        if not isinstance(raw_path, list) or not 1 <= len(raw_path) <= 4 or any(
                not isinstance(name, str) or not name.strip() for name in raw_path):
            raise ProductSourceError("产品档案商品分类路径无效")
        archive_path = tuple(clean_category_name(name) for name in raw_path)
        product_domain, level_two, level_three, level_four = (*archive_path, *("" for _ in range(4 - len(archive_path))))
    else:
        product_domain = clean_category_name(row.get("product_domain"))
        level_two = clean_category_name(row.get("category_a"))
        level_three = clean_category_name(row.get("category_b"))
        level_four = clean_category_name(row.get("levelFour"))
        if level_four and not all((product_domain, level_two, level_three)):
            raise ProductSourceError("子分类缺少完整上级路径")
        archive_path = tuple(name for name in (product_domain, level_two, level_three, level_four) if name)
    category_a = product_domain or level_two or "未分类"
    category_b = level_two or category_a
    category_c = level_three or category_b
    raw_parameters = (
        row.get("parameterPreviewRows")
        or row.get("parameter_preview_rows")
        or row.get("parameterRows")
        or row.get("parameter_rows")
        or []
    )
    if isinstance(raw_parameters, dict):
        raw_parameters = [raw_parameters]
    archive_parameters = []
    for index, parameter in enumerate(raw_parameters if isinstance(raw_parameters, list) else []):
        if not isinstance(parameter, dict):
            continue
        values = {
            "id": str(parameter.get("id") or parameter.get("code") or index + 1),
            "scheme": str(parameter.get("scheme") or parameter.get("planPara") or "").strip(),
            "tender": str(parameter.get("tender") or "").strip(),
            "bid": str(parameter.get("bid") or "").strip(),
        }
        if any(values[key] for key in ("scheme", "tender", "bid")):
            archive_parameters.append(values)
    image_slots = []
    raw_images = row.get("product_images") or row.get("productImages") or []
    if isinstance(raw_images, str):
        raw_images = [raw_images]
    for image_url in raw_images if isinstance(raw_images, list) else []:
        try:
            slot = urllib.parse.parse_qs(urllib.parse.urlsplit(str(image_url)).query).get("slot", [""])[0]
        except (TypeError, ValueError):
            slot = ""
        slot = str(slot or "").strip().lower()
        if slot and slot not in image_slots:
            image_slots.append(slot)
        if len(image_slots) >= 4:
            break
    if not image_slots and bool(row.get("has_image")):
        image_slots = ["cover"]
    commodity = dict(row["commodity"]) if isinstance(row.get("commodity"), dict) else None
    product_attribute = _product_attribute(row.get("productAttribute", row.get("product_attribute")))
    if commodity is not None:
        # Keep the member product's attribute in its existing commodity
        # snapshot.  This is product-level data, separate from the commodity's
        # own commodityAttribute value.
        commodity["productAttribute"] = product_attribute
    private_price_info = row.get("priceInfo") if isinstance(row.get("priceInfo"), dict) else {}
    return {
        "product_archive_id": product_archive_id,
        # The mall-facing name is the archive short name. Keep the full name
        # separately for detail display and search.
        "name": str(row.get("abbr") or row.get("label") or "").strip() or f"产品 {product_archive_id}",
        "full_name": str(row.get("label") or "").strip(),
        "kingdee_code": str(row.get("kingdeeCode") or "").strip(),
        "lifecycle": str(row.get("lifecycle") or "").strip(),
        "packaging_method": str(row.get("package_info") or "").strip(),
        "configuration_info": str(row.get("config_info") or "").strip(),
        "has_installation_fee": _boolean_value(row.get("hasInstallationFee", row.get("has_installation_fee"))),
        "installation_fee": _decimal_or_none(row.get("installationFee", row.get("installation_fee"))),
        "has_debugging_fee": _boolean_value(row.get("hasDebuggingFee", row.get("has_debugging_fee"))),
        "debugging_fee": _decimal_or_none(row.get("debuggingFee", row.get("debugging_fee"))),
        "brand": str(row.get("product_brand") or "").strip(),
        "model": str(row.get("product_model") or "").strip(),
        "product_domain": product_domain,
        "category_a": category_a,
        "category_b": category_b,
        "category_c": category_c,
        "category_d": level_four,
        "archive_path": archive_path,
        "category_a_sort_order": _category_sort_order(row.get("product_domain_sort_order")),
        "category_b_sort_order": _category_sort_order(row.get("category_a_sort_order")),
        "category_c_sort_order": _category_sort_order(row.get("category_b_sort_order")),
        "usage_guide": str(row.get("plan_para") or "").strip(),
        "specs": str(row.get("spec_text") or "").strip(),
        "unit": str(row.get("quantity_unit") or "个").strip() or "个",
        "unit_price": _decimal_or_none(row.get("unit_price")),
        "a0_price": _decimal_or_none(row.get("a0_price", private_price_info.get("a0Auto"))),
        "bom_price": _decimal_or_none(row.get("bom_price", private_price_info.get("bomPrice"))),
        "salesperson_price": _decimal_or_none(row.get("salesperson_price")),
        "distributor_price": _decimal_or_none(row.get("distributor_price")),
        "budget_price": _decimal_or_none(row.get("budget_price")),
        "market_reference_price": _decimal_or_none(row.get("market_reference_price")),
        "description": str(row.get("comments") or "").strip(),
        "archive_parameters": archive_parameters,
        "is_active": bool(row.get("is_active", True)),
        "has_image": bool(row.get("has_image")),
        "image_slots": image_slots,
        "archive_updated_at": archive_updated_at,
        "product_attribute": product_attribute,
        "commodity": commodity,
    }


def _normalize_category_row(row):
    """Map the taxonomy payload onto the category fields used by the mall."""
    if not isinstance(row, dict):
        raise ProductSourceError("产品档案目录包含无效分类数据")
    normalized = dict(row)
    product_domain = clean_category_name(row.get("product_domain"))
    category_a = clean_category_name(row.get("category_a")) or product_domain
    category_b = clean_category_name(row.get("category_b")) or category_a
    category_c = clean_category_name(row.get("category_c")) or category_b
    if not category_a:
        raise ProductSourceError("产品档案目录包含无效分类路径")
    normalized.update({
        "product_domain": product_domain or category_a,
        "category_a": category_a,
        "category_b": category_b,
        "category_c": category_c,
    })
    # Product rows expose category_a/category_b as level two/three, whereas
    # taxonomy rows expose category_a/category_b/category_c as levels one to
    # three. Normalize the taxonomy sort fields to the latter path.
    if row.get("product_domain_sort_order") not in (None, ""):
        normalized.update({
            "category_a_sort_order": _category_sort_order(row.get("product_domain_sort_order")),
            "category_b_sort_order": _category_sort_order(row.get("category_a_sort_order")),
            "category_c_sort_order": _category_sort_order(row.get("category_b_sort_order")),
        })
    else:
        normalized.update({
            "category_a_sort_order": _category_sort_order(row.get("category_a_sort_order")),
            "category_b_sort_order": _category_sort_order(row.get("category_b_sort_order")),
            "category_c_sort_order": _category_sort_order(row.get("category_c_sort_order")),
        })
    return normalized


def _catalog_page(data, expected_total, label):
    items = data.get('items') if isinstance(data, dict) else None
    total = data.get('total') if isinstance(data, dict) else None
    if not isinstance(items, list) or type(total) is not int or total < 0:
        raise ProductSourceError(f'产品档案{label}目录返回格式无效')
    if expected_total is not None and total != expected_total:
        raise ProductSourceError(f'产品档案{label}目录在分页期间变化，请重试')
    return items, total


def _fetch_category_nodes():
    """The dedicated directory includes empty fourth-level nodes and their archive order."""
    rows = []
    fields = ("productDomain", "levelTwo", "levelThree", "levelFour")
    page = 1
    total = None
    seen_ids, seen_paths = set(), set()
    while True:
        data = _request_json(f"categories/?page={page}&pageSize=200")
        items, total = _catalog_page(data, total, '分类')
        for item in items:
            depth = item.get("level") if isinstance(item, dict) else None
            if type(depth) is not int or depth not in (1, 2, 3, 4):
                raise ProductSourceError("产品档案分类层级无效")
            category_id, sort_order = item.get('id'), item.get('sortOrder')
            if type(category_id) is not int or category_id <= 0 or type(sort_order) is not int:
                raise ProductSourceError('产品档案分类编号或排序无效')
            path = tuple(clean_category_name(item.get(key)) for key in fields[:depth])
            if not all(path):
                raise ProductSourceError("产品档案分类路径不完整")
            if category_id in seen_ids or path in seen_paths:
                raise ProductSourceError('产品档案分类目录分页重复，请重试')
            seen_ids.add(category_id); seen_paths.add(path)
            rows.append({**item, "archive_path": path, "archive_order": (sort_order + 1) * 10})
        if len(rows) > total:
            raise ProductSourceError('产品档案分类目录数量不一致，请重试')
        if len(rows) == total:
            return rows
        if not items:
            raise ProductSourceError("产品档案分类目录分页不完整")
        page += 1


def _fetch_catalog():
    page = 1
    page_size = 200
    rows = []
    category_rows = []
    total = None
    seen_ids = set()
    products_path = str(_catalog_settings().get("PRODUCTS_PATH") or "products/")
    while True:
        separator = "&" if "?" in products_path else "?"
        payload = _request_json(f"{products_path}{separator}{urllib.parse.urlencode({'page': page, 'pageSize': page_size})}")
        items, total = _catalog_page(payload, total, '商品')
        for item in items:
            row = _normalize_row(item)
            if row['product_archive_id'] in seen_ids:
                raise ProductSourceError('产品档案商品目录分页重复，请重试')
            seen_ids.add(row['product_archive_id'])
            rows.append(row)
        if not category_rows and isinstance(payload.get("categories"), list):
            category_rows = [_normalize_category_row(item) for item in payload["categories"]]
        if len(rows) > total:
            raise ProductSourceError('产品档案商品目录数量不一致，请重试')
        if len(rows) == total:
            return rows, _fetch_category_nodes() or category_rows
        if not items:
            raise ProductSourceError('产品档案商品目录分页不完整')
        page += 1


def _fetch_products():
    """Backward-compatible product-only fetch helper used by older callers."""
    return _fetch_catalog()[0]


def _category_media_url(value):
    url = str(value or "").strip() if isinstance(value, str) else ""
    if not url or url.startswith("//"):
        return ""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    if url.startswith("/") and not parsed.netloc:
        return url
    if parsed.scheme in {"http", "https"} and parsed.netloc and not parsed.username and not parsed.password:
        return url
    return ""


def _category_media(row):
    videos = []
    # An explicit list (including an empty one) supersedes the old single URL.
    # Keep archive order: this is also the order used for continuous playback.
    if isinstance(row.get("introductionVideos"), list):
        for item in row["introductionVideos"]:
            if not isinstance(item, dict):
                continue
            url = _category_media_url(item.get("url"))
            if url:
                videos.append({
                    "title": str(item.get("title") or "").strip()[:200],
                    "body": str(item.get("body") or "").strip(),
                    "url": url,
                })
        video_url = videos[0]["url"] if videos else ""
    else:
        video_url = _category_media_url(row.get("introductionVideoUrl"))
        if video_url:
            videos.append({"title": "系列介绍视频", "body": "", "url": video_url})
    files = []
    for item in row.get("introductionFiles") if isinstance(row.get("introductionFiles"), list) else []:
        if not isinstance(item, dict):
            continue
        url = _category_media_url(item.get("url"))
        if url:
            files.append({"name": str(item.get("name") or "介绍文件").strip()[:200], "url": url})
    return video_url, files, videos


def _source_path(row):
    if row.get("archive_path"):
        return row["archive_path"]
    # The older flat taxonomy repeats the parent for missing lower levels.
    path = []
    for key in ("category_a", "category_b", "category_c", "category_d"):
        name = row.get(key)
        if name and (not path or name != path[-1] or key == "category_d"):
            path.append(name)
    return tuple(path)


def _sync_category_nodes(rows, taxonomy):
    orders = {}
    for row in (*rows, *taxonomy):
        path = _source_path(row)
        for index in range(len(path)):
            key = path[:index + 1]
            rank = row.get(f"category_{'abcd'[index]}_sort_order", 1000000)
            orders[key] = min(orders.get(key, 1000000), rank)
    for row in taxonomy:
        if "archive_order" in row:
            orders[_source_path(row)] = row["archive_order"]

    by_path = {}
    for depth in range(1, 5):
        paths = [path for path in orders if len(path) == depth]
        if not paths:
            continue
        parents = {path: by_path[path[:-1]].pk if depth > 1 else None for path in paths}
        query = Category.objects.filter(parent_id__in=set(parents.values())) if depth > 1 else Category.objects.filter(parent__isnull=True)
        existing = {(node.parent_id, node.name): node for node in query}
        create, update = [], []
        for path in sorted(paths, key=lambda path: (orders[path], path)):
            order = orders[path]
            node = existing.get((parents[path], path[-1]))
            if node is None:
                node = Category(parent_id=parents[path], name=path[-1], display_order=Decimal(order))
                create.append(node)
            values = dict(sort_order=order, source_sort_order=order, source_origin="product_archive",
                          status=node.mall_status_override or "active")
            if depth > 1:
                values["display_order"] = Decimal(order)
            if node.pk and any(getattr(node, field) != value for field, value in values.items()):
                update.append(node)
            for field, value in values.items():
                setattr(node, field, value)
            by_path[path] = node
        Category.objects.bulk_create(create, batch_size=100)
        if update:
            Category.objects.bulk_update(update, ["sort_order", "source_sort_order", "display_order", "source_origin", "status"], batch_size=100)
    return by_path


def _catalog_code(row):
    domain_text = row["product_domain"]
    scope = "own" if any(word in domain_text for word in ("自制", "自有", "迈杰")) else "partner"
    category_text = f'{row["category_a"]} {row["category_b"]} {row["category_c"]}'
    if any(word in category_text for word in ("显示", "音频", "教学", "多媒体", "终端", "黑板")):
        product_type = "multimedia"
    elif any(word in category_text for word in ("家具", "桌", "椅", "柜")):
        product_type = "furniture"
    elif any(word in category_text for word in ("软件", "平台", "系统", "授权")):
        product_type = "software"
    else:
        product_type = "other"
    return f"{scope}_{product_type}"


def _sku_for(row, product=None):
    preferred = row["kingdee_code"][:100]
    fallback = f'ARCHIVE-{row["product_archive_id"]}'[:100]
    for candidate in (preferred, fallback):
        if not candidate:
            continue
        query = Product.objects.filter(sku=candidate)
        if product is not None:
            query = query.exclude(pk=product.pk)
        if not query.exists():
            return candidate
    return f'ARCHIVE-{row["product_archive_id"]}-{uuid.uuid4().hex[:8]}'[:100]


def product_catalog_sync_due():
    interval = max(int(_catalog_settings().get("SYNC_INTERVAL_SECONDS", 300)), 0)
    if interval == 0:
        return True
    latest = Product.objects.filter(product_archive_id__isnull=False).aggregate(value=Max("archive_synced_at"))["value"]
    return latest is None or (timezone.now() - latest).total_seconds() >= interval


def _upsert_products(rows, category_rows=None):
    now = timezone.now()
    category_rows = [item for item in (category_rows or []) if isinstance(item, dict)]
    source_ids = [row["product_archive_id"] for row in rows]
    source_id_set = set(source_ids)
    nodes = _sync_category_nodes(rows, category_rows)

    # Category media belongs to the archive taxonomy, never to a product in it.
    # A later archive snapshot without a file clears the stale local link.
    media_updates = []
    for row in category_rows:
        path = _source_path(row)
        category = nodes[path]
        video_url, files, videos = _category_media(row)
        if (category.introduction_video_url != video_url
                or category.introduction_files != files
                or category.introduction_videos != videos):
            category.introduction_video_url = video_url
            category.introduction_files = files
            category.introduction_videos = videos
            media_updates.append(category)
    if media_updates:
        Category.objects.bulk_update(
            media_updates, fields=["introduction_video_url", "introduction_files", "introduction_videos"], batch_size=100,
        )

    catalog_codes = {_catalog_code(row) for row in rows}
    catalogs = {
        item.code: item
        for item in ProductCatalog.objects.filter(code__in=catalog_codes)
    }
    existing = {
        product.product_archive_id: product
        for product in Product.objects.filter(product_archive_id__in=source_id_set)
    }
    used_skus = {
        product.sku: product.product_archive_id
        for product in Product.objects.exclude(sku__isnull=True).exclude(sku="")
    }
    assigned_skus = set()
    product_fields = [
        "kingdee_code", "archive_updated_at", "archive_synced_at", "commodity_info", "sku", "name", "full_name",
        "lifecycle", "packaging_method", "configuration_info", "has_installation_fee", "installation_fee",
        "has_debugging_fee", "debugging_fee", "category",
        "mall_catalog", "brand", "model", "description", "usage_guide", "specs", "archive_parameters", "unit", "guide_price",
        "cost_price", "a1_price", "a0_price", "bom_price", "salesperson_price", "dealer_price", "budget_price",
        "market_reference_price", "status", "is_deleted", "updated_at",
    ]
    created_products = []
    updated_products = []
    for row in rows:
        source_id = row["product_archive_id"]
        product = existing.get(source_id)
        preferred = row["kingdee_code"][:100]
        fallback = f'ARCHIVE-{source_id}'[:100]
        sku = next(
            (candidate for candidate in (preferred, fallback) if candidate and candidate not in assigned_skus and (
                candidate not in used_skus or used_skus[candidate] == source_id
            )),
            f'ARCHIVE-{source_id}-{uuid.uuid4().hex[:8]}'[:100],
        )
        assigned_skus.add(sku)
        category = nodes[_source_path(row)]
        defaults = {
            "kingdee_code": row["kingdee_code"],
            "archive_updated_at": row["archive_updated_at"],
            "archive_synced_at": now,
            "commodity_info": row.get("commodity") or None,
            "updated_at": now,
            "sku": sku,
            "name": row["name"][:200],
            "full_name": row["full_name"][:255],
            "kingdee_code": row["kingdee_code"][:128],
            "lifecycle": row["lifecycle"][:64],
            "packaging_method": row["packaging_method"],
            "configuration_info": row["configuration_info"],
            "has_installation_fee": row["has_installation_fee"],
            "installation_fee": row["installation_fee"] if row["has_installation_fee"] else None,
            "has_debugging_fee": row["has_debugging_fee"],
            "debugging_fee": row["debugging_fee"] if row["has_debugging_fee"] else None,
            "category": category,
            "mall_catalog": catalogs.get(_catalog_code(row)),
            "brand": row["brand"][:100],
            "model": row["model"][:100],
            "description": row["description"],
            "usage_guide": row["usage_guide"],
            "specs": row["specs"],
            "archive_parameters": row["archive_parameters"],
            "unit": row["unit"][:20],
            "guide_price": _first_configured_price(
                row["market_reference_price"],
                row["budget_price"],
                row["distributor_price"],
                row["salesperson_price"],
                row["unit_price"],
            ),
            "cost_price": row["unit_price"],
            "a1_price": row["unit_price"],
            "a0_price": row.get("a0_price"),
            "bom_price": row.get("bom_price"),
            "salesperson_price": row["salesperson_price"],
            "dealer_price": row["distributor_price"],
            "budget_price": row["budget_price"],
            "market_reference_price": row["market_reference_price"],
            "status": "active" if row["is_active"] else "inactive",
            "is_deleted": False,
        }
        if product is None:
            created_products.append(Product(product_archive_id=source_id, **defaults))
        else:
            for field, value in defaults.items():
                setattr(product, field, value)
            updated_products.append(product)

    if created_products:
        Product.objects.bulk_create(created_products, batch_size=200)
    if updated_products:
        Product.objects.bulk_update(updated_products, fields=product_fields, batch_size=200)
    products_by_source_id = {
        product.product_archive_id: product
        for product in [*created_products, *updated_products]
    }
    approved_temp_products = TempProductConversionRequest.objects.filter(
        status="approved",
        archive_product_id__in=products_by_source_id,
    ).values_list("temp_product_id", "archive_product_id")
    for temp_product_id, archive_product_id in approved_temp_products:
        synced_product = products_by_source_id.get(archive_product_id)
        if synced_product is not None:
            TempProduct.objects.filter(id=temp_product_id).exclude(
                converted_product_id=synced_product.id,
            ).update(
                converted=True,
                conversion_status="converted",
                converted_product_archive_id=archive_product_id,
                converted_product=synced_product,
                updated_at=now,
            )

    image_rows = list(ProductMedia.objects.filter(
        product_id__in=[product.id for product in products_by_source_id.values()], type="image",
    ).order_by("sort_order", "id"))
    images_by_product = {}
    for image in image_rows:
        images_by_product.setdefault(image.product_id, []).append(image)
    media_creates = []
    media_updates = []
    media_deletes = []
    for row in rows:
        product = products_by_source_id[row["product_archive_id"]]
        # Only source-proxied media belong to this sync. Keep any mall-local
        # attachments on the product untouched.
        existing_images = [
            image for image in images_by_product.get(product.id, [])
            if image.url.startswith("/api/maijie-mall/product-archive-products/")
        ]
        desired_urls = []
        for slot in row.get("image_slots") or []:
            base_url = f"/api/maijie-mall/product-archive-products/{row['product_archive_id']}/image"
            desired_urls.append(base_url if slot == "cover" else f"{base_url}?{urllib.parse.urlencode({'slot': slot})}")
        for index, image_url in enumerate(desired_urls):
            image = existing_images[index] if index < len(existing_images) else None
            if image is None:
                media_creates.append(ProductMedia(product=product, type="image", url=image_url, sort_order=index))
            else:
                changed = False
                if image.url != image_url:
                    image.url = image_url
                    changed = True
                if image.sort_order != index:
                    image.sort_order = index
                    changed = True
                if changed:
                    media_updates.append(image)
        for image in existing_images[len(desired_urls):]:
            media_deletes.append(image.id)
    if media_creates:
        ProductMedia.objects.bulk_create(media_creates, batch_size=200)
    if media_updates:
        ProductMedia.objects.bulk_update(media_updates, fields=["url", "sort_order"], batch_size=200)
    if media_deletes:
        ProductMedia.objects.filter(id__in=media_deletes).delete()

    deactivated = Product.objects.filter(product_archive_id__isnull=False).exclude(product_archive_id__in=source_id_set).update(
        status="inactive", archive_synced_at=now,
    )

    # The archive taxonomy can be renamed or re-parented. Keep only nodes from
    # the current source tree, while preserving categories used by local mall data.
    source_category_ids = {category.pk for category in nodes.values()}

    protected_category_ids = set(Product.objects.filter(
        product_archive_id__isnull=True,
        is_deleted=False,
    ).values_list("category_id", flat=True))
    protected_category_ids.update(TempProduct.objects.exclude(
        target_category_id=None,
    ).values_list("target_category_id", flat=True))
    protected_category_ids.update(Category.objects.filter(name="未分类").values_list("id", flat=True))
    # A mall-local category may be created before its first product is added.
    # It is a deliberate display configuration, not stale archive taxonomy.
    protected_category_ids.update(Category.objects.filter(
        source_origin="local",
    ).values_list("id", flat=True))

    parent_by_id = dict(Category.objects.values_list("id", "parent_id"))
    pending = list(protected_category_ids)
    while pending:
        parent_id = parent_by_id.get(pending.pop())
        if parent_id and parent_id not in protected_category_ids:
            protected_category_ids.add(parent_id)
            pending.append(parent_id)

    stale_category_ids = set(parent_by_id) - source_category_ids - protected_category_ids
    if stale_category_ids:
        Category.objects.filter(id__in=stale_category_ids).update(
            status="inactive",
            source_origin="legacy",
            mall_status_override="",
            updated_at=now,
        )
    return {
        "created": len(created_products),
        "updated": len(updated_products),
        "deactivated": deactivated,
        "active_count": Product.objects.filter(product_archive_id__isnull=False, status="active", is_deleted=False).count(),
    }


def _start_background_product_sync(*, force=False):
    owns_distributed_lock = not force
    if owns_distributed_lock:
        interval = max(int(_catalog_settings().get("SYNC_INTERVAL_SECONDS", 300)), 10)
        lock_timeout = min(interval, 60)
        if not cache.add(_PRODUCT_SYNC_BACKGROUND_LOCK, "1", timeout=lock_timeout):
            return False

    def refresh():
        close_old_connections()
        try:
            sync_product_catalog(force=force)
        except Exception:
            _logger.exception("Unable to refresh product catalog in background")
        finally:
            if owns_distributed_lock:
                cache.delete(_PRODUCT_SYNC_BACKGROUND_LOCK)
            close_old_connections()

    Thread(target=refresh, name="mall-product-catalog-sync", daemon=True).start()
    return True


def sync_product_catalog(*, force=False, background=False):
    if background:
        if cache.get(_PRODUCT_SYNC_ACTIVE_LOCK):
            return {"skipped": True, "in_progress": True}, True
        if not force and not product_catalog_sync_due():
            return {"skipped": True}, False
        if Product.objects.filter(product_archive_id__isnull=False).exists():
            _start_background_product_sync(force=force)
            return {"skipped": True, "in_progress": True}, True

    if not force and not product_catalog_sync_due():
        return {
            "skipped": True,
            "active_count": Product.objects.filter(product_archive_id__isnull=False, status="active", is_deleted=False).count(),
        }
    if not _PRODUCT_SYNC_LOCAL_LOCK.acquire(blocking=False):
        return {
            "skipped": True,
            "in_progress": True,
            "active_count": Product.objects.filter(product_archive_id__isnull=False, status="active", is_deleted=False).count(),
        }
    active_token = None
    try:
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [_PRODUCT_SYNC_LOCK_ID])
                    if not cursor.fetchone()[0]:
                        return {
                            "skipped": True,
                            "in_progress": True,
                            "active_count": Product.objects.filter(product_archive_id__isnull=False, status="active", is_deleted=False).count(),
                        }
            if not force and not product_catalog_sync_due():
                return {
                    "skipped": True,
                    "active_count": Product.objects.filter(product_archive_id__isnull=False, status="active", is_deleted=False).count(),
                }
            active_token = uuid.uuid4().hex
            cache.set(_PRODUCT_SYNC_ACTIVE_LOCK, active_token, timeout=60)
            source_rows, category_rows = _fetch_catalog()
            result = _upsert_products(source_rows, category_rows)
            result["source"] = "product-archive"
            return result
    finally:
        if active_token and cache.get(_PRODUCT_SYNC_ACTIVE_LOCK) == active_token:
            cache.delete(_PRODUCT_SYNC_ACTIVE_LOCK)
        _PRODUCT_SYNC_LOCAL_LOCK.release()


def request_product_image(product_archive_id, *, method="GET", variant="thumbnail", slot="cover"):
    normalized_variant = str(variant or "thumbnail").strip().lower()
    max_bytes = PRODUCT_IMAGE_VARIANT_MAX_BYTES.get(normalized_variant)
    if max_bytes is None:
        raise ProductSourceError("产品图片规格不正确")
    image_endpoint = "image-original" if normalized_variant == "original" else "image"
    path = f"products/{urllib.parse.quote(str(product_archive_id), safe='-')}/{image_endpoint}/"
    query = {} if normalized_variant == "original" else {"variant": normalized_variant}
    normalized_slot = str(slot or "cover").strip().lower()
    if normalized_slot and normalized_slot != "cover":
        query["slot"] = normalized_slot
    if query:
        path = f"{path}?{urllib.parse.urlencode(query)}"
    request = urllib.request.Request(_catalog_url(path), method=method, headers=_request_headers())
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            content_length = response.headers.get("Content-Length")
            try:
                if content_length is not None and int(content_length) > max_bytes:
                    raise ProductSourceError("产品图片超过大小限制")
            except (TypeError, ValueError):
                pass
            body = b"" if method == "HEAD" else response.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise ProductSourceError("产品图片超过大小限制")
            return {
                "body": body,
                "content_type": response.headers.get("Content-Type") or "application/octet-stream",
                "content_length": content_length,
                "cache_control": response.headers.get("Cache-Control") or "private, max-age=300",
            }
    except urllib.error.HTTPError as exc:
        raise ProductSourceError(f"产品图片读取失败：{exc.code}") from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        raise ProductSourceError("产品档案内部服务暂时不可用") from exc
