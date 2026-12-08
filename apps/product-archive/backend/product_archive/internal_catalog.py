from __future__ import annotations

import hashlib
import json
import os
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlencode
from django.conf import settings
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, F, IntegerField, Prefetch, Q, Value, When
from django.db.models.functions import Coalesce
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from product_identity.service_auth import InternalServiceAuthError, validate_internal_service_request

from .image_cache import (
    normalize_product_image_slot,
    normalize_product_image_variant,
    product_image_slots,
    product_image_slot_url,
    read_product_image_variant,
)
from .models import (
    ProductArchiveCategory,
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveInternalProductCreateRequest,
    ProductArchiveParameter,
    ProductArchiveProduct,
    ProductArchiveProductParameter,
    ProductArchiveStandardBom,
    ProductArchiveStandardBomNode,
)
from .file_access import local_file_relative_path, resolve_product_archive_file_path
from .category_media import category_media_payload, _serve_media
from .price_calculation import with_calculated_product_auto_prices
from .commodity_service import commodity_summary_map
from .domains import BY_NAME
from .domains.context import installed as domain_storage_installed, mutation_scope, public_storage, storage_scope


CABLE_PRODUCT_DOMAINS = ("教室线材", "配套线材", "线材")
INACTIVE_LIFECYCLES = {"淘汰产品", "已淘汰", "淘汰", "停产", "下架"}
INACTIVE_STATUSES = {"停售", "停产", "已淘汰", "淘汰", "下架", "已下架"}
CATALOG_MANUAL_FIELDS = (
    ("productManual", "产品说明书"),
    ("installManual", "安装调试说明书"),
    ("manual", "使用说明书"),
)

MALL_DETAIL_FIELDS = {
    "id", "kingdeeCode", "name", "shortName", "model", "brand", "unit",
    "productDomain", "levelTwo", "category", "levelFour", "status", "lifecycle", "productAttribute", "revision",
    "packageInfo", "configInfo", "packageSize", "grossWeight", "netWeight",
    "productNetWeight", "productSize", "size", "dimensions",
    "hasDebuggingFee", "debuggingFee", "hasInstallationFee", "installationFee",
    "imageThumb", "imagePreview", "sizeImageThumb", "sizeImagePreview",
    "detailImageThumbs", "detailImagePreviews",
    "otherImageThumbs", "otherImagePreviews", "documentUrls", "parameterRows",
    "optionalGroups", "commodity", "commodityId", "commodityProductId",
    "commodityFields", "commodityValues", "commodityValueLabels",
}
MALL_OPTION_FIELDS = {
    "id", "productId", "name", "shortName", "model", "brand", "unit", "status",
    "imageThumb", "quantity", "sortOrder", "priceInfo",
}
MALL_PRICE_FIELDS = {
    "a1Auto", "a1Approved", "salespersonAuto", "dealerAuto", "budgetAuto", "marketAuto",
}
MALL_CERTIFICATE_FIELDS = {
    "id", "name", "type", "productType", "materialTags", "materialTag", "previewText",
    "previewUrl", "previewFileName", "previewFileType", "expireDate", "source", "status",
}
PRODUCT_DETAIL_ALLOWED_SERVICES = ("maijie-mall-backend", "competitive-backend")
PRODUCT_CREATE_ROOT_FIELDS = {"schemaVersion", "product", "parameters", "certificates"}
PRODUCT_CREATE_PRODUCT_FIELDS = {
    "kingdeeCode",
    "name",
    "shortName",
    "model",
    "brand",
    "unit",
    "productDomain",
    "levelTwo",
    "category",
    "levelFour",
    "status",
    "lifecycle",
    "productAttribute",
    "configInfo",
    "packageInfo",
    "packageSize",
    "productSize",
    "grossWeight",
    "netWeight",
    "hasDebuggingFee",
    "debuggingFee",
    "hasInstallationFee",
    "installationFee",
    "customFields",
    "optionalProductIds",
}
PRODUCT_CREATE_TEXT_FIELDS = {
    "kingdeeCode": (128, "金蝶代码"),
    "name": (255, "产品名称"),
    "shortName": (255, "产品简称"),
    "model": (255, "规格型号"),
    "brand": (128, "品牌"),
    "unit": (64, "单位"),
    "productDomain": (128, "产品域"),
    "levelTwo": (128, "一级分类"),
    "category": (128, "二级分类"),
    "levelFour": (128, "三级分类"),
    "status": (64, "产品状态"),
    "lifecycle": (64, "生命周期"),
    "productAttribute": (16, "产品属性"),
    "configInfo": (10000, "配置信息"),
    "packageInfo": (10000, "包装方式"),
}
PRODUCT_CREATE_DISALLOWED_IDENTITY_FIELDS = {
    "id",
    "internalId",
    "code",
    "kingdee_code",
    "kingdee",
    "sourceKingdee",
    "sourceProductId",
    "source_product_id",
    "sourceProductCode",
    "source_product_code",
    "archiveProductId",
    "archive_product_id",
    "legacyKingdeeCode",
}
PRODUCT_CREATE_PARAMETER_FIELDS = {"code", "bid", "tender", "scheme", "tag", "note"}
PRODUCT_CREATE_SHARED_PARAMETER_FIELDS = {"sourceParameterId"}
PRODUCT_CREATE_MAX_PARAMETERS = 100
PRODUCT_CREATE_MAX_IMAGES = 105
PRODUCT_CREATE_MAX_IMAGE_TOTAL_SIZE = 200 * 1024 * 1024


class ProductCreateApiError(ValueError):
    def __init__(self, code, message, *, status=400, details=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details


def _json_response(payload, status=200):
    return JsonResponse(payload, status=status, json_dumps_params={"ensure_ascii": False})


def _require_catalog_access(request, *, allowed_services=None):
    try:
        return validate_internal_service_request(
            request,
            allowed_services=(
                allowed_services
                if allowed_services is not None
                else getattr(settings, "PRODUCT_ARCHIVE_CATALOG_ALLOWED_SERVICES", ("cable-mall-backend",))
            ),
        ), None
    except InternalServiceAuthError as exc:
        return None, _json_response(
            {"ok": False, "code": exc.code, "error": str(exc)},
            status=exc.status_code,
        )


def _decimal_value(value):
    if value in (None, ""):
        return Decimal("0.00")
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0.00")


def _first_price(price_info, *keys):
    for key in keys:
        value = price_info.get(key)
        if value not in (None, ""):
            return _decimal_value(value)
    return Decimal("0.00")


def _first_optional_price(price_info, *keys):
    """Preserve the difference between an unconfigured price and zero."""
    for key in keys:
        value = price_info.get(key)
        if value not in (None, ""):
            return _decimal_value(value)
    return None


def _fee_presence(value):
    """Normalize the archive's boolean-like fee flags for internal consumers."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "y", "是", "有"}


def _fee_amount(payload, presence_key, amount_key):
    enabled = _fee_presence(payload.get(presence_key))
    raw = payload.get(amount_key)
    return enabled, (_decimal_value(raw) if enabled and raw not in (None, "") else None)


def _parameter_text(product):
    values = []
    seen = set()
    for parameter in product.archive_parameters.all():
        if parameter.deleted_at is not None:
            continue
        value = str(parameter.scheme or parameter.tender or parameter.bid or "").strip()
        if value and value not in seen:
            seen.add(value)
            values.append(value)
    return " / ".join(values)


def _parameter_preview_rows(product):
    return [
        {
            "id": parameter.code,
            "scheme": str(parameter.scheme or "").strip(),
            "tender": str(parameter.tender or "").strip(),
            "bid": str(parameter.bid or "").strip(),
        }
        for parameter in product.archive_parameters.all()
        if parameter.deleted_at is None
        and any((parameter.scheme, parameter.tender, parameter.bid))
    ]


def _category_tree_sort_orders():
    category_rows = list(
        ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").order_by(
            "level",
            "sort_order",
            "id",
        )
    )
    if category_rows:
        orders = {}
        for row in category_rows:
            own_order = (row.sort_order + 1) * 10
            if row.level == 1 and row.parent_id is None:
                orders[(row.name, "", "")] = (own_order, 1000, 1000)
            elif row.level == 2 and row.parent is not None:
                domain_order = (row.parent.sort_order + 1) * 10
                orders[(row.parent.name, row.name, "")] = (domain_order, own_order, 1000)
            elif row.level == 3 and row.parent is not None and row.parent.parent is not None:
                domain = row.parent.parent
                level_two = row.parent
                orders[(domain.name, level_two.name, row.name)] = (
                    (domain.sort_order + 1) * 10,
                    (level_two.sort_order + 1) * 10,
                    own_order,
                )
        return orders

    tree = ProductArchiveCategoryTree.objects.filter(key="default").only("items").first()
    items = tree.items if tree and isinstance(tree.items, list) else []
    orders = {}
    for domain_index, domain in enumerate(items, start=1):
        if not isinstance(domain, dict):
            continue
        domain_name = str(domain.get("name") or "").strip()
        if not domain_name:
            continue
        domain_order = domain_index * 10
        orders[(domain_name, "", "")] = (domain_order, 1000, 1000)
        children = domain.get("children") if isinstance(domain.get("children"), list) else []
        for level_two_index, level_two in enumerate(children, start=1):
            if not isinstance(level_two, dict):
                continue
            level_two_name = str(level_two.get("name") or "").strip()
            if not level_two_name:
                continue
            level_two_order = level_two_index * 10
            orders[(domain_name, level_two_name, "")] = (domain_order, level_two_order, 1000)
            categories = level_two.get("children") if isinstance(level_two.get("children"), list) else []
            for category_index, category in enumerate(categories, start=1):
                if not isinstance(category, dict):
                    continue
                category_name = str(category.get("name") or "").strip()
                if not category_name:
                    continue
                orders[(domain_name, level_two_name, category_name)] = (
                    domain_order,
                    level_two_order,
                    category_index * 10,
                )
    return orders


def _catalog_category_rows():
    """Export the archive taxonomy independently of product rows.

    Mall synchronization must receive empty categories as well as categories
    that currently contain products. Keep this payload flat because the mall
    sync already uses the same three-level path fields for product rows.
    """
    category_rows = list(
        ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").order_by(
            "level",
            "sort_order",
            "id",
        )
    )
    result = []
    if category_rows:
        for row in category_rows:
            if row.level == 1 and row.parent_id is None:
                domain = row.name
                level_two = domain
                level_three = domain
                domain_order = level_two_order = category_order = row.sort_order
            elif row.level == 2 and row.parent is not None:
                domain = row.parent.name
                level_two = row.name
                level_three = level_two
                domain_order = row.parent.sort_order
                level_two_order = category_order = row.sort_order
            elif row.level == 3 and row.parent is not None and row.parent.parent is not None:
                domain = row.parent.parent.name
                level_two = row.parent.name
                level_three = row.name
                domain_order = row.parent.parent.sort_order
                level_two_order = row.parent.sort_order
                category_order = row.sort_order
            else:
                continue
            category_payload = {
                "product_domain": domain,
                "category_a": domain,
                "category_b": level_two,
                "category_c": level_three,
                "product_domain_sort_order": (domain_order + 1) * 10,
                "category_a_sort_order": (level_two_order + 1) * 10,
                "category_b_sort_order": (category_order + 1) * 10,
                "category_c_sort_order": (category_order + 1) * 10,
            }
            media = category_media_payload(row)
            category_payload["introductionVideoUrl"] = media["video"]["url"] if media["video"] else ""
            category_payload["introductionVideos"] = [
                {"title": item["title"], "body": item["body"], "url": item["url"]} for item in media["videos"]
            ]
            category_payload["introductionFiles"] = [
                {"name": item["name"], "url": item["url"]} for item in media["files"]
            ]
            result.append(category_payload)
        return result

    tree = ProductArchiveCategoryTree.objects.filter(key="default").only("items").first()
    items = tree.items if tree and isinstance(tree.items, list) else []
    for domain_index, domain_row in enumerate(items, start=1):
        if not isinstance(domain_row, dict):
            continue
        domain = str(domain_row.get("name") or "").strip()
        if not domain:
            continue
        domain_order = domain_index * 10
        result.append({
            "product_domain": domain,
            "category_a": domain,
            "category_b": domain,
            "category_c": domain,
            "product_domain_sort_order": domain_order,
            "category_a_sort_order": domain_order,
            "category_b_sort_order": domain_order,
            "category_c_sort_order": domain_order,
        })
        for level_two_index, level_two_row in enumerate(domain_row.get("children") or [], start=1):
            if not isinstance(level_two_row, dict):
                continue
            level_two = str(level_two_row.get("name") or "").strip()
            if not level_two:
                continue
            level_two_order = level_two_index * 10
            result.append({
                "product_domain": domain,
                "category_a": domain,
                "category_b": level_two,
                "category_c": level_two,
                "product_domain_sort_order": domain_order,
                "category_a_sort_order": level_two_order,
                "category_b_sort_order": level_two_order,
                "category_c_sort_order": level_two_order,
            })
            for category_index, category_row in enumerate(level_two_row.get("children") or [], start=1):
                if not isinstance(category_row, dict):
                    continue
                category = str(category_row.get("name") or "").strip()
                if not category:
                    continue
                category_order = category_index * 10
                result.append({
                    "product_domain": domain,
                    "category_a": domain,
                    "category_b": level_two,
                    "category_c": category,
                    "product_domain_sort_order": domain_order,
                    "category_a_sort_order": level_two_order,
                    "category_b_sort_order": category_order,
                    "category_c_sort_order": category_order,
                })
    return result


def _internal_category_row(row):
    ancestors = [row]
    current = row.parent
    while current is not None and len(ancestors) < 4:
        ancestors.insert(0, current)
        current = current.parent
    media = category_media_payload(row)
    video = media["video"]
    if video:
        video = {**video, "serviceUrl": f"/api/internal/product-catalog/categories/{row.pk}/media/video/"}
    files = [
        {**item, "serviceUrl": f"/api/internal/product-catalog/categories/{row.pk}/media/files/{item['id']}/"}
        for item in media["files"]
    ]
    return {
        "id": row.pk,
        "key": row.key,
        "parentId": row.parent_id,
        "level": row.level,
        "name": row.name,
        "sortOrder": row.sort_order,
        "productDomain": ancestors[0].name,
        "levelTwo": ancestors[1].name if len(ancestors) > 1 else "",
        "levelThree": ancestors[2].name if len(ancestors) > 2 else "",
        "levelFour": ancestors[3].name if len(ancestors) > 3 else "",
        "introductionVideoUrl": video["url"] if video else "",
        "introductionVideo": video,
        "introductionVideos": [
            {**item, "serviceUrl": f"/api/internal/product-catalog/categories/{row.pk}/media/videos/{item['id']}/"}
            for item in media["videos"]
        ],
        "introductionFiles": files,
    }


@csrf_exempt
def product_catalog_categories(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    page = _positive_int(request.GET.get("page"), 1, maximum=100000)
    page_size = _positive_int(request.GET.get("pageSize"), 100, maximum=200)
    queryset = ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").order_by(
        "level", "parent_id", "sort_order", "pk",
    )
    level = str(request.GET.get("level") or "").strip()
    if level:
        if level not in {"1", "2", "3", "4"}:
            return _json_response({"ok": False, "error": "分类层级无效"}, status=400)
        queryset = queryset.filter(level=int(level))
    total = queryset.count()
    items = [_internal_category_row(row) for row in queryset[(page - 1) * page_size:page * page_size]]
    return _json_response({"ok": True, "items": items, "total": total, "page": page, "pageSize": page_size})


@csrf_exempt
def product_catalog_category_detail(request, category_id):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    category = ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").filter(pk=category_id).first()
    if category is None:
        return _json_response({"ok": False, "error": "分类不存在"}, status=404)
    return _json_response({"ok": True, "item": _internal_category_row(category)})


def product_catalog_category_video(request, category_id, video_id=None):
    if request.method not in {"GET", "HEAD"}:
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    return _serve_media(request, category_id, video_id=video_id)


def product_catalog_category_file(request, category_id, file_id):
    if request.method not in {"GET", "HEAD"}:
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    return _serve_media(request, category_id, file_id)


def _product_category_sort_orders(product, category_orders):
    domain = str(product.product_domain or "").strip()
    level_two = str(product.level_two or "").strip()
    category = str(product.category or "").strip()
    domain_order = category_orders.get((domain, "", ""), (1000, 1000, 1000))[0]
    level_two_order = category_orders.get((domain, level_two, ""), (domain_order, 1000, 1000))[1]
    category_order = category_orders.get(
        (domain, level_two, category),
        (domain_order, level_two_order, 1000),
    )[2]
    return domain_order, level_two_order, category_order


def _product_is_active(product):
    lifecycle = str(product.lifecycle or "").strip()
    status = str(product.status or "").strip()
    return lifecycle not in INACTIVE_LIFECYCLES and status not in INACTIVE_STATUSES


def _catalog_manuals(payload):
    document_urls = payload.get("documentUrls")
    if not isinstance(document_urls, dict):
        return []
    return [
        {"key": key, "label": label, "url": url}
        for key, label in CATALOG_MANUAL_FIELDS
        if (url := str(document_urls.get(key) or "").strip())
    ]


def _catalog_category_path_names(product):
    # Display fallbacks in category_a/category_b are not taxonomy nodes.
    path = []
    for value in (product.product_domain, product.level_two, product.category, product.level_four):
        name = str(value or "").strip()
        if not name:
            break
        path.append(name)
    return path


def _catalog_product_payload(
    request, product, category_orders=None, commodity_summary=None, *, include_admin_prices=False,
):
    payload = product.payload if isinstance(product.payload, dict) else {}
    price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
    price_info = with_calculated_product_auto_prices(price_info, product_domain=product.product_domain)
    category_a = str(product.level_two or "").strip() or "未分类"
    category_b = str(product.category or "").strip() or "其他"
    domain_order, category_a_order, category_b_order = _product_category_sort_orders(
        product,
        category_orders or {},
    )
    parameter_text = _parameter_text(product) or str(payload.get("configInfo") or "").strip()
    image_urls, image_preview_urls = _catalog_image_urls(request, product)
    is_active = _product_is_active(product)
    has_debugging_fee, debugging_fee = _fee_amount(payload, "hasDebuggingFee", "debuggingFee")
    has_installation_fee, installation_fee = _fee_amount(payload, "hasInstallationFee", "installationFee")
    comments = " / ".join(
        value
        for value in (
            str(payload.get("configInfo") or "").strip(),
            str(payload.get("packageInfo") or "").strip(),
        )
        if value
    )
    result = {
        # There is exactly one product identifier in this contract: the
        # database primary key. The only business code is kingdeeCode.
        "id": product.pk,
        "kingdeeCode": str(product.kingdee_code or "").strip(),
        "label": product.name,
        "product_brand": product.brand,
        "product_model": product.model,
        "abbr": product.short_name,
        "lifecycle": product.lifecycle,
        "productAttribute": getattr(product, "product_attribute", "普通产品") or "普通产品",
        "package_info": str(payload.get("packageInfo") or "").strip(),
        "config_info": str(payload.get("configInfo") or "").strip(),
        "category_a": category_a,
        "category_b": category_b,
        "levelFour": product.level_four,
        "categoryPath": _catalog_category_path_names(product),
        "product_domain": str(product.product_domain or "").strip(),
        "product_domain_sort_order": domain_order,
        "category_a_sort_order": category_a_order,
        "category_b_sort_order": category_b_order,
        "product_images": image_urls,
        "product_image_previews": image_preview_urls,
        "plan_para": parameter_text,
        "parameterPreviewRows": _parameter_preview_rows(product),
        "spec_text": product.short_name or product.model or product.name,
        "quantity_unit": product.unit,
        "unit_price": _first_price(price_info, "a1Approved"),
        "salesperson_price": _first_optional_price(price_info, "salespersonAuto"),
        "distributor_price": _first_price(price_info, "dealerAuto"),
        "budget_price": _first_price(price_info, "budgetAuto"),
        "market_reference_price": _first_price(price_info, "marketAuto"),
        "comments": comments,
        # Product service fees are single-unit archive values.  Consumers must
        # multiply them by their selected quantity; a missing value means the
        # product has no configured fee yet.
        "hasDebuggingFee": has_debugging_fee,
        "debuggingFee": debugging_fee,
        "hasInstallationFee": has_installation_fee,
        "installationFee": installation_fee,
        "phase": 2 if is_active else 5,
        "archive_updated_at": product.updated_at.isoformat() if product.updated_at else None,
        "is_active": is_active,
        "has_image": bool(image_urls),
        # Internal consumers need the exact per-product mapping so the mall
        # can disable incompatible attribute values when switching styles.
        "commodity": commodity_summary,
    }
    if include_admin_prices:
        result["a0_price"] = _first_optional_price(price_info, "a0Auto")
        result["bom_price"] = _first_optional_price(price_info, "bomPrice")
    if _truthy(request.GET.get("includeManuals")):
        result["manuals"] = _catalog_manuals(payload)
    return result


def _competitive_catalog_product_payload(product, category_orders=None):
    payload = product.payload if isinstance(product.payload, dict) else {}
    price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
    price_info = with_calculated_product_auto_prices(price_info, product_domain=product.product_domain)
    category_a = str(product.level_two or "").strip() or "未分类"
    category_b = str(product.category or "").strip() or "其他"
    domain_order, category_a_order, category_b_order = _product_category_sort_orders(
        product,
        category_orders or {},
    )
    config_info = str(payload.get("configInfo") or "").strip()
    package_info = str(payload.get("packageInfo") or "").strip()
    is_active = _product_is_active(product)
    return {
        "id": product.pk,
        "kingdeeCode": str(product.kingdee_code or "").strip(),
        "label": product.name,
        "product_brand": product.brand,
        "product_model": product.model,
        "abbr": product.short_name,
        "category_a": category_a,
        "category_b": category_b,
        "levelFour": product.level_four,
        "categoryPath": _catalog_category_path_names(product),
        "product_domain": str(product.product_domain or "").strip(),
        "product_domain_sort_order": domain_order,
        "category_a_sort_order": category_a_order,
        "category_b_sort_order": category_b_order,
        "plan_para": config_info,
        "spec_text": product.short_name or product.model or product.name,
        "quantity_unit": product.unit,
        "unit_price": _first_price(price_info, "a1Approved"),
        "salesperson_price": _first_optional_price(price_info, "salespersonAuto"),
        "distributor_price": _first_price(price_info, "dealerAuto"),
        "budget_price": _first_price(price_info, "budgetAuto"),
        "market_reference_price": _first_price(price_info, "marketAuto"),
        "comments": " / ".join(value for value in (config_info, package_info) if value),
        "phase": 2 if is_active else 5,
        "archive_updated_at": product.updated_at.isoformat() if product.updated_at else None,
        "is_active": is_active,
        "has_image": bool(product_image_slots(product)),
    }


def _wire_products():
    parameters = ProductArchiveProductParameter.objects.filter(deleted_at__isnull=True).order_by("id")
    return (
        ProductArchiveProduct.objects
        .filter(product_domain__in=CABLE_PRODUCT_DOMAINS, deleted_at__isnull=True)
        .prefetch_related(Prefetch("archive_parameters", queryset=parameters))
        .order_by("level_two", "category", "name", "id")
    )


def _all_products():
    return ProductArchiveProduct.objects.filter(deleted_at__isnull=True)


def _catalog_products_queryset(*, q, exclude_eliminated, requested_product_ids):
    products = _all_products()
    if exclude_eliminated:
        products = products.exclude(
            Q(lifecycle__in=INACTIVE_LIFECYCLES) | Q(status__in=INACTIVE_STATUSES)
        )
    if requested_product_ids:
        products = products.filter(pk__in=requested_product_ids)
    if q:
        products = products.filter(
            Q(name__icontains=q)
            | Q(short_name__icontains=q)
            | Q(model__icontains=q)
            | Q(brand__icontains=q)
            | Q(kingdee_code__icontains=q)
            | Q(product_domain__icontains=q)
            | Q(level_two__icontains=q)
            | Q(category__icontains=q)
            | Q(level_four__icontains=q)
        )
    return products


def _catalog_category_values(products, field_name, fallback, *, sort_key=None):
    values = {
        str(value or "").strip() or fallback
        for value in products.order_by().values_list(field_name, flat=True)
    }
    return sorted(values, key=sort_key or (lambda value: (value.casefold(), value)))


def _filter_catalog_category(products, field_name, value, fallback):
    if not value:
        return products
    if value == fallback:
        return products.filter(Q(**{field_name: ""}) | Q(**{f"{field_name}__isnull": True}))
    return products.filter(**{field_name: value})


def _ordered_catalog_products(products):
    inactive = Q(lifecycle__in=INACTIVE_LIFECYCLES) | Q(status__in=INACTIVE_STATUSES)
    return products.annotate(
        _catalog_inactive=Case(
            When(inactive, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        ),
        _catalog_domain_order=Coalesce(
            Case(When(category_node__level=4, then=F("category_node__parent__parent__parent__sort_order")), default=F("category_node__parent__parent__sort_order")),
            Value(1000),
            output_field=IntegerField(),
        ),
        _catalog_level_two_order=Coalesce(
            Case(When(category_node__level=4, then=F("category_node__parent__parent__sort_order")), default=F("category_node__parent__sort_order")),
            Value(1000),
            output_field=IntegerField(),
        ),
        _catalog_level_four_order=Case(When(category_node__level=4, then=F("category_node__sort_order")), default=Value(1000), output_field=IntegerField()),
        _catalog_category_order=Coalesce(
            Case(When(category_node__level=4, then=F("category_node__parent__sort_order")), default=F("category_node__sort_order")),
            Value(1000),
            output_field=IntegerField(),
        ),
    ).order_by(
        "_catalog_inactive",
        "_catalog_domain_order",
        "_catalog_level_two_order",
        "_catalog_category_order",
        "_catalog_level_four_order",
        "product_domain",
        "level_two",
        "category",
        "name",
        "short_name",
        "id",
    )


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _positive_int(value, default: int, *, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return min(max(parsed, 1), maximum)


def _product_ids(value) -> set[int]:
    result = set()
    for raw_value in str(value or "").replace("，", ",").split(","):
        try:
            product_id = int(raw_value.strip())
        except (TypeError, ValueError):
            continue
        if product_id > 0:
            result.add(product_id)
    return result


def _text_values(value, *, maximum=100) -> list[str]:
    result = []
    seen = set()
    for raw_value in str(value or "").replace("，", ",").split(","):
        item = raw_value.strip()
        normalized = item.casefold()
        if not item or normalized in seen:
            continue
        seen.add(normalized)
        result.append(item)
        if len(result) >= maximum:
            break
    return result


def _catalog_search_text(item) -> str:
    return " ".join(
        str(item.get(key) or "")
        for key in (
            "label",
            "abbr",
            "product_model",
            "product_brand",
            "kingdeeCode",
            "product_domain",
            "category_a",
            "category_b",
        )
    ).casefold()


def _catalog_image_urls(request, product):
    thumbnails = []
    previews = []
    for slot in product_image_slots(product):
        base_path = f"/api/internal/product-catalog/products/{product.pk}/image/"
        thumbnails.append(request.build_absolute_uri(
            f"{base_path}?{urlencode({'slot': slot, 'variant': 'thumbnail'})}"
        ))
        previews.append(request.build_absolute_uri(
            f"{base_path}?{urlencode({'slot': slot, 'variant': 'preview'})}"
        ))
    return thumbnails, previews


def _product_image_response(request, product):
    slot = normalize_product_image_slot(request.GET.get("slot") or "cover")
    # Internal list consumers should be bounded by default. A caller must
    # explicitly request preview when it is actually opening an image.
    variant = normalize_product_image_variant(request.GET.get("variant") or "thumbnail")
    if not slot or not variant:
        return _json_response({"ok": False, "error": "Invalid image variant"}, status=400)
    if not product_image_slot_url(product, slot):
        return _json_response({"ok": False, "error": "Product image not found"}, status=404)
    try:
        raw = read_product_image_variant(product, slot, variant)
    except (FileNotFoundError, OSError, ValueError):
        return _json_response({"ok": False, "error": "Product image not found"}, status=404)
    response = HttpResponse(b"" if request.method == "HEAD" else raw, content_type="image/jpeg")
    response["Content-Length"] = str(len(raw))
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _mall_price_info(value, *, include_admin_prices=False):
    source = value if isinstance(value, dict) else {}
    result = {key: source.get(key) for key in MALL_PRICE_FIELDS if source.get(key) not in (None, "")}
    if include_admin_prices:
        result["a0Auto"] = _first_optional_price(source, "a0Auto")
        result["bomPrice"] = _first_optional_price(source, "bomPrice")
    return result


def _mall_optional_groups(value):
    groups = []
    for group in value if isinstance(value, list) else []:
        if not isinstance(group, dict):
            continue
        items = []
        for option in group.get("items") if isinstance(group.get("items"), list) else []:
            if not isinstance(option, dict):
                continue
            item = {key: option.get(key) for key in MALL_OPTION_FIELDS if key in option}
            price_info = _mall_price_info(item.get("priceInfo"))
            if price_info:
                item["priceInfo"] = price_info
            else:
                item.pop("priceInfo", None)
            items.append(item)
        groups.append({
            "id": group.get("id"),
            "name": str(group.get("name") or "").strip(),
            "selectionType": group.get("selectionType"),
            "required": bool(group.get("required")),
            "sortOrder": group.get("sortOrder", 0),
            "items": items,
        })
    return groups


def _mall_product_detail_payload(product, *, include_admin_prices=False):
    # Import lazily so the internal catalog remains independent from the
    # browser-facing view module during Django URL initialization.
    from .views import certificate_product_id_list, certificate_to_dict, product_detail_to_dict

    raw = product_detail_to_dict(product, field_permissions=None, request=None, include_bom=False)
    detail = {key: raw.get(key) for key in MALL_DETAIL_FIELDS if key in raw}
    video = (product.payload or {}).get("introductionVideo")
    video_path = _product_introduction_video_path(product)
    detail["introductionVideo"] = {
        "fileName": str(video.get("fileName") or video_path.name),
        "fileType": "video/mp4" if video_path.suffix.lower() == ".mp4" else "video/webm",
        "size": video_path.stat().st_size,
    } if video_path else None
    detail["priceInfo"] = _mall_price_info(raw.get("priceInfo"), include_admin_prices=include_admin_prices)
    detail["optionalGroups"] = _mall_optional_groups(raw.get("optionalGroups"))
    _add_optional_screen_compatibility(detail["optionalGroups"])
    slug = BY_NAME.get(str(product.product_domain or "").strip())
    def product_certificates():
        certificate_rows = ProductArchiveCertificate.objects.filter(
            deleted_at__isnull=True,
        ).order_by("id")
        return [
            certificate_to_dict(certificate)
            for certificate in certificate_rows
            if str(product.pk) in certificate_product_id_list(certificate)
            or str(certificate.owner_product_id or "") == str(product.pk)
        ]

    if slug and domain_storage_installed():
        # Product details are requested by archive ID without a browser domain
        # path. Read its certificate copies and bindings from that domain.
        with storage_scope(slug):
            certificates = product_certificates()
    else:
        certificates = product_certificates()
    detail["related"] = {
        "certificates": [
            {key: certificate.get(key) for key in MALL_CERTIFICATE_FIELDS if key in certificate}
            for certificate in certificates
        ],
    }
    return detail


def _add_optional_screen_compatibility(groups):
    """Expose only compatibility metadata, using one batch for all option groups."""
    items = [item for group in groups for item in group["items"]]
    ids = {item.get("productId") for item in items if item.get("productId")}
    if not ids:
        return
    products = list(ProductArchiveProduct.objects.filter(pk__in=ids, deleted_at__isnull=True))
    summaries = commodity_summary_map(products)
    metadata = {}
    for product in products:
        summary = summaries.get(product.pk, {})
        if product.screen_count or product.category == "讲台显示器系列产品":
            metadata[product.pk] = {"screenRole": "display", "screenCount": product.screen_count}
        elif "讲台屏幕支架" in {summary.get("name"), summary.get("shortName")}:
            count = next((
                {"单屏": 1, "双屏": 2}.get(str(field.get("value") or "").strip())
                for field in summary.get("fields", [])
                if field.get("name") == "屏幕数量" and field.get("enabled")
            ), None)
            metadata[product.pk] = {"screenRole": "bracket", "screenCount": count}
    for item in items:
        item.update(metadata.get(item.get("productId"), {}))


def _product_introduction_video_path(product):
    video = (product.payload or {}).get("introductionVideo")
    if not isinstance(video, dict):
        return None
    relative_path = local_file_relative_path(video.get("url"))
    if not relative_path.startswith("product_videos/"):
        return None
    disk_path = resolve_product_archive_file_path(relative_path)
    if disk_path.suffix.lower() not in {".mp4", ".webm"} or not disk_path.is_file():
        return None
    return disk_path


def _local_file_references(value):
    references = set()
    if isinstance(value, dict):
        for child in value.values():
            references.update(_local_file_references(child))
    elif isinstance(value, list):
        for child in value:
            references.update(_local_file_references(child))
    elif isinstance(value, str):
        relative_path = local_file_relative_path(value)
        if relative_path:
            references.add(relative_path)
    return references


@csrf_exempt
def product_catalog_product_detail(request, product_id):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    identity, denied = _require_catalog_access(request, allowed_services=PRODUCT_DETAIL_ALLOWED_SERVICES)
    if denied is not None:
        return denied
    product = ProductArchiveProduct.objects.filter(pk=product_id, deleted_at__isnull=True).first()
    if product is None:
        return _json_response({"ok": False, "error": "Product not found"}, status=404)
    response = _json_response({
        "ok": True,
        "item": _mall_product_detail_payload(
            product, include_admin_prices=identity.get("serviceName") == "maijie-mall-backend",
        ),
    })
    response["Cache-Control"] = "private, max-age=300"
    return response


@csrf_exempt
def product_catalog_product_video(request, product_id):
    if request.method not in {"GET", "HEAD"}:
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request, allowed_services=("maijie-mall-backend",))
    if denied is not None:
        return denied
    product = ProductArchiveProduct.objects.filter(pk=product_id, deleted_at__isnull=True).first()
    video_path = _product_introduction_video_path(product) if product else None
    if video_path is None:
        return _json_response({"ok": False, "error": "Product video not found"}, status=404)

    from .views import product_archive_file_response

    response = product_archive_file_response(video_path, video_path.name, request=request)
    response["Cache-Control"] = "private, no-store"
    return response


@csrf_exempt
def product_catalog_product_asset(request, product_id):
    if request.method not in {"GET", "HEAD"}:
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request, allowed_services=("maijie-mall-backend",))
    if denied is not None:
        return denied
    product = ProductArchiveProduct.objects.filter(pk=product_id, deleted_at__isnull=True).first()
    if product is None:
        return _json_response({"ok": False, "error": "Product not found"}, status=404)

    requested_path = str(request.GET.get("relativePath") or "").strip().lstrip("/")
    relative_path = local_file_relative_path(f"/files/product_archive/{requested_path}")
    if not relative_path or relative_path not in _local_file_references(_mall_product_detail_payload(product)):
        return _json_response({"ok": False, "error": "Product asset not found"}, status=404)
    disk_path = resolve_product_archive_file_path(relative_path)
    if not disk_path.is_file():
        return _json_response({"ok": False, "error": "Product asset not found"}, status=404)

    from .views import product_archive_file_response

    response = product_archive_file_response(disk_path, disk_path.name)
    response["Cache-Control"] = "private, max-age=300"
    return response


@csrf_exempt
def cable_catalog_health(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    identity, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    return _json_response({
        "ok": True,
        "source": "product-archive",
        "serviceName": identity.get("serviceName"),
        "productCount": _wire_products().count(),
    })


@csrf_exempt
def cable_catalog_products(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    category_orders = _category_tree_sort_orders()
    products = list(_wire_products())
    commodity_summaries = commodity_summary_map(products)
    items = [_catalog_product_payload(request, product, category_orders, commodity_summaries.get(product.pk)) for product in products]
    return _json_response({
        "ok": True,
        "source": "product-archive",
        "items": items,
        "total": len(items),
        "categories": _catalog_category_rows(),
    })


def _product_create_error_response(error):
    payload = {
        "ok": False,
        "code": error.code,
        "error": str(error),
    }
    if error.details:
        payload["details"] = error.details
    return _json_response(payload, status=error.status)


def _reject_unknown_create_fields(payload, allowed_fields, label, code):
    unknown_fields = sorted(set(payload) - set(allowed_fields))
    if unknown_fields:
        raise ProductCreateApiError(
            code,
            f"{label}包含不支持的字段：{'、'.join(unknown_fields)}",
            details={"fields": unknown_fields},
        )


def _internal_product_create_payload(request):
    from .views import parse_body

    content_type = str(request.content_type or "").lower()
    if content_type == "application/json":
        payload = parse_body(request)
        if payload is None:
            if getattr(request, "_product_archive_body_too_large", False):
                raise ProductCreateApiError("REQUEST_TOO_LARGE", "请求数据过大", status=413)
            raise ProductCreateApiError("INVALID_JSON", "请求体必须是有效的 JSON 对象")
        return payload
    if content_type == "multipart/form-data":
        try:
            raw_payload = request.POST.get("payload")
        except RequestDataTooBig as exc:
            raise ProductCreateApiError("REQUEST_TOO_LARGE", "请求数据过大", status=413) from exc
        if not raw_payload:
            raise ProductCreateApiError(
                "PAYLOAD_REQUIRED",
                "multipart/form-data 请求必须包含 payload JSON 字段",
            )
        try:
            payload = json.loads(raw_payload)
        except (TypeError, json.JSONDecodeError) as exc:
            raise ProductCreateApiError("INVALID_JSON", "payload 必须是有效的 JSON 对象") from exc
        if not isinstance(payload, dict):
            raise ProductCreateApiError("INVALID_JSON", "payload 必须是有效的 JSON 对象")
        return payload
    raise ProductCreateApiError(
        "UNSUPPORTED_MEDIA_TYPE",
        "Content-Type 必须是 application/json 或 multipart/form-data",
        status=415,
    )


def _normalize_internal_product_create_payload(request, *, payload=None):
    from .views import (
        bounded_text,
        normalize_optional_product_ids,
        normalize_product_attribute,
        product_category_text,
        text,
        validate_parameter_required_payload,
    )

    if payload is None:
        payload = _internal_product_create_payload(request)

    _reject_unknown_create_fields(
        payload,
        PRODUCT_CREATE_ROOT_FIELDS,
        "请求体",
        "UNSUPPORTED_ROOT_FIELD",
    )
    schema_version = payload.get("schemaVersion")
    if isinstance(schema_version, bool) or schema_version != 1:
        raise ProductCreateApiError(
            "UNSUPPORTED_SCHEMA_VERSION",
            "schemaVersion 必须为整数 1",
        )
    if "certificates" in payload:
        raise ProductCreateApiError(
            "CERTIFICATES_NOT_SUPPORTED",
            "当前新增产品接口不处理证书，请不要提交 certificates 字段",
        )

    raw_product = payload.get("product")
    if not isinstance(raw_product, dict):
        raise ProductCreateApiError("INVALID_PRODUCT", "product 必须是 JSON 对象")
    legacy_identity_fields = sorted(
        set(raw_product).intersection(PRODUCT_CREATE_DISALLOWED_IDENTITY_FIELDS)
    )
    if legacy_identity_fields:
        raise ProductCreateApiError(
            "UNSUPPORTED_PRODUCT_IDENTITY_FIELD",
            "产品只允许使用数据库自增 ID 和 kingdeeCode，不接受旧身份字段",
            details={"fields": legacy_identity_fields},
        )
    _reject_unknown_create_fields(
        raw_product,
        PRODUCT_CREATE_PRODUCT_FIELDS,
        "product",
        "UNSUPPORTED_PRODUCT_FIELD",
    )

    product = dict(raw_product)
    for key, (max_length, label) in PRODUCT_CREATE_TEXT_FIELDS.items():
        if key in product and product[key] is not None and not isinstance(product[key], str):
            raise ProductCreateApiError(
                "INVALID_PRODUCT_FIELD",
                f"{label}必须是字符串",
                details={"field": key},
            )
        if key in product:
            product[key] = bounded_text(product.get(key), max_length, label)
    product["kingdeeCode"] = bounded_text(
        product.get("kingdeeCode"),
        128,
        "金蝶代码",
        required=True,
    )
    product["name"] = bounded_text(
        product.get("name"),
        255,
        "产品名称",
        required=True,
    )
    product["productDomain"] = bounded_text(
        product.get("productDomain"),
        128,
        "产品域",
        required=True,
    )
    if "productAttribute" in product:
        product["productAttribute"] = normalize_product_attribute(
            product.get("productAttribute"),
            strict=True,
        )

    for key, label in (("packageSize", "包装尺寸"), ("productSize", "产品尺寸")):
        value = product.get(key)
        if key in product and value not in (None, "") and not isinstance(value, (dict, str)):
            raise ProductCreateApiError(
                "INVALID_PRODUCT_FIELD",
                f"{label}必须是尺寸对象或长*宽*高字符串",
                details={"field": key},
            )
    for key, label in (
        ("grossWeight", "产品毛重"),
        ("netWeight", "产品净重"),
        ("debuggingFee", "调试费"),
        ("installationFee", "安装费"),
    ):
        value = product.get(key)
        if key in product and value not in (None, "") and (
            isinstance(value, bool) or not isinstance(value, (int, float, str))
        ):
            raise ProductCreateApiError(
                "INVALID_PRODUCT_FIELD",
                f"{label}必须是数字",
                details={"field": key},
            )
    for key, label in (
        ("hasDebuggingFee", "是否有调试费"),
        ("hasInstallationFee", "是否有安装费"),
    ):
        if key in product and not isinstance(product[key], bool):
            raise ProductCreateApiError(
                "INVALID_PRODUCT_FIELD",
                f"{label}必须是布尔值",
                details={"field": key},
            )

    if "customFields" in product:
        custom_fields = product.get("customFields")
        if not isinstance(custom_fields, dict):
            raise ProductCreateApiError(
                "INVALID_CUSTOM_FIELDS",
                "customFields 必须是 JSON 对象",
            )
    if "optionalProductIds" in product:
        product["optionalProductIds"] = [
            int(value)
            for value in normalize_optional_product_ids(product.get("optionalProductIds"))
        ]

    # Hash stable normalized input before looking at mutable module settings.
    # A successful promotion must still replay after a category/field changes.
    for key in ('productDomain', 'levelTwo', 'category', 'levelFour'):
        product[key] = product_category_text(product.get(key))

    raw_parameters = payload.get("parameters", {})
    if not isinstance(raw_parameters, dict):
        raise ProductCreateApiError("INVALID_PARAMETERS", "parameters 必须是 JSON 对象")
    _reject_unknown_create_fields(
        raw_parameters,
        {"unique", "shared"},
        "parameters",
        "UNSUPPORTED_PARAMETER_GROUP",
    )
    unique_rows = raw_parameters.get("unique", [])
    shared_rows = raw_parameters.get("shared", [])
    if not isinstance(unique_rows, list) or not isinstance(shared_rows, list):
        raise ProductCreateApiError(
            "INVALID_PARAMETERS",
            "parameters.unique 和 parameters.shared 必须是数组",
        )
    if len(unique_rows) + len(shared_rows) > PRODUCT_CREATE_MAX_PARAMETERS:
        raise ProductCreateApiError(
            "TOO_MANY_PARAMETERS",
            f"一次最多创建或绑定 {PRODUCT_CREATE_MAX_PARAMETERS} 个参数",
        )

    normalized_unique = []
    requested_parameter_codes = set()
    for index, row in enumerate(unique_rows, start=1):
        if not isinstance(row, dict):
            raise ProductCreateApiError(
                "INVALID_PARAMETER",
                f"parameters.unique[{index - 1}] 必须是 JSON 对象",
            )
        _reject_unknown_create_fields(
            row,
            PRODUCT_CREATE_PARAMETER_FIELDS,
            f"parameters.unique[{index - 1}]",
            "UNSUPPORTED_PARAMETER_FIELD",
        )
        for key in PRODUCT_CREATE_PARAMETER_FIELDS:
            if key in row and row[key] is not None and not isinstance(row[key], str):
                raise ProductCreateApiError(
                    "INVALID_PARAMETER_FIELD",
                    f"独有参数第 {index} 项的 {key} 必须是字符串",
                    details={"index": index - 1, "field": key},
                )
        normalized = {
            key: text(row.get(key))
            for key in PRODUCT_CREATE_PARAMETER_FIELDS
            if key in row
        }
        if normalized.get("code"):
            normalized["code"] = bounded_text(
                normalized["code"],
                128,
                f"独有参数第 {index} 项编号",
            )
            if normalized["code"] in requested_parameter_codes:
                raise ProductCreateApiError(
                    "DUPLICATE_PARAMETER_CODE",
                    f"参数编号重复：{normalized['code']}",
                    status=409,
                )
            requested_parameter_codes.add(normalized["code"])
        validate_parameter_required_payload(normalized)
        if len(normalized.get("tag", "")) > 64:
            raise ProductCreateApiError(
                "INVALID_PARAMETER_FIELD",
                f"独有参数第 {index} 项的 tag 不能超过64个字符",
                details={"index": index - 1, "field": "tag"},
            )
        normalized_unique.append(normalized)

    normalized_shared = []
    requested_source_codes = set()
    for index, row in enumerate(shared_rows, start=1):
        if not isinstance(row, dict):
            raise ProductCreateApiError(
                "INVALID_SHARED_PARAMETER",
                f"parameters.shared[{index - 1}] 必须是 JSON 对象",
            )
        _reject_unknown_create_fields(
            row,
            PRODUCT_CREATE_SHARED_PARAMETER_FIELDS,
            f"parameters.shared[{index - 1}]",
            "UNSUPPORTED_SHARED_PARAMETER_FIELD",
        )
        source_parameter_id = row.get("sourceParameterId")
        if not isinstance(source_parameter_id, str):
            raise ProductCreateApiError(
                "INVALID_SHARED_PARAMETER",
                f"共有参数第 {index} 项的 sourceParameterId 必须是字符串",
                details={"index": index - 1, "field": "sourceParameterId"},
            )
        source_parameter_id = bounded_text(
            source_parameter_id,
            128,
            f"共有参数第 {index} 项来源编号",
            required=True,
        )
        if source_parameter_id in requested_source_codes:
            raise ProductCreateApiError(
                "DUPLICATE_SHARED_PARAMETER",
                f"共有参数重复：{source_parameter_id}",
                status=409,
            )
        requested_source_codes.add(source_parameter_id)
        normalized_shared.append({"sourceParameterId": source_parameter_id})

    return {
        "schemaVersion": 1,
        "product": product,
        "parameters": {
            "unique": normalized_unique,
            "shared": normalized_shared,
        },
    }


def _validate_internal_product_create_configuration(product):
    from .views import current_category_tree_items, list_product_field_definitions, validate_product_category_path

    if 'customFields' in product:
        allowed = {field['key'].split('.', 1)[1] for field in list_product_field_definitions()
                   if str(field.get('key') or '').startswith('customFields.')}
        unknown = sorted(set(product['customFields']) - allowed)
        if unknown:
            raise ProductCreateApiError('UNKNOWN_CUSTOM_FIELD', f"自定义字段不存在：{'、'.join(unknown)}",
                                        details={'fields': unknown})
    validate_product_category_path(product, current_category_tree_items(), require_domain=True)


def _internal_product_create_idempotency_key(request):
    key = str(request.headers.get("Idempotency-Key") or "").strip()
    if not key:
        raise ProductCreateApiError(
            "IDEMPOTENCY_KEY_REQUIRED",
            "必须提供 Idempotency-Key 请求头",
            status=422,
        )
    if len(key) > 128 or any(character.isspace() for character in key):
        raise ProductCreateApiError(
            "INVALID_IDEMPOTENCY_KEY",
            "Idempotency-Key 不能超过128个字符且不能包含空白字符",
            status=422,
        )
    return key


def _internal_product_create_images(request):
    if str(request.content_type or "").lower() != "multipart/form-data":
        return []
    unknown_file_fields = sorted(set(request.FILES) - {"images"})
    if unknown_file_fields:
        raise ProductCreateApiError(
            "UNSUPPORTED_FILE_FIELD",
            f"请求包含不支持的文件字段：{'、'.join(unknown_file_fields)}",
            details={"fields": unknown_file_fields},
        )
    uploads = request.FILES.getlist("images")
    if len(uploads) > PRODUCT_CREATE_MAX_IMAGES:
        raise ProductCreateApiError(
            "TOO_MANY_IMAGES",
            f"产品图片最多上传 {PRODUCT_CREATE_MAX_IMAGES} 张",
            status=413,
        )

    from .views import PRODUCT_ARCHIVE_FILE_MAX_SIZE, uploaded_file_kind, uploaded_file_metadata

    total_size = 0
    normalized = []
    for index, uploaded in enumerate(uploads, start=1):
        file_size = int(getattr(uploaded, "size", 0) or 0)
        if file_size <= 0:
            raise ProductCreateApiError("INVALID_IMAGE", f"第 {index} 张图片内容为空")
        if file_size > PRODUCT_ARCHIVE_FILE_MAX_SIZE:
            raise ProductCreateApiError(
                "IMAGE_TOO_LARGE",
                f"第 {index} 张图片不能超过{PRODUCT_ARCHIVE_FILE_MAX_SIZE // (1024 * 1024)}MB",
                status=413,
            )
        total_size += file_size
        if total_size > PRODUCT_CREATE_MAX_IMAGE_TOTAL_SIZE:
            raise ProductCreateApiError(
                "IMAGES_TOO_LARGE",
                "产品图片总大小不能超过200MB",
                status=413,
            )

        header = uploaded.read(256)
        uploaded.seek(0)
        if uploaded_file_kind(header=header) != "image":
            raise ProductCreateApiError("INVALID_IMAGE", f"第 {index} 个文件不是支持的图片")
        suffix, detected_type = uploaded_file_metadata(header)
        claimed_type = str(getattr(uploaded, "content_type", "") or "").strip().lower()
        if claimed_type and claimed_type not in {detected_type, "application/octet-stream"}:
            raise ProductCreateApiError(
                "INVALID_IMAGE_CONTENT_TYPE",
                f"第 {index} 张图片内容与声明类型不一致",
            )
        digest = hashlib.sha256()
        for chunk in uploaded.chunks():
            digest.update(chunk)
        uploaded.seek(0)
        normalized.append({
            "upload": uploaded,
            "suffix": suffix,
            "contentType": detected_type,
            "manifest": {
                "fileName": Path(str(uploaded.name or f"image-{index}")).name,
                "contentType": detected_type,
                "size": file_size,
                "sha256": digest.hexdigest(),
            },
        })
    return normalized


def _internal_product_create_hash(payload, image_manifests=None):
    hash_payload = payload
    if image_manifests:
        hash_payload = {"payload": payload, "images": image_manifests}
    serialized = json.dumps(
        hash_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _store_internal_product_create_images(images):
    if not images:
        return [], []
    from .views import product_archive_file_root, product_archive_file_url, safe_filename_part

    urls = []
    paths = []
    try:
        target_dir = product_archive_file_root() / "product_images" / timezone.localdate().strftime("%Y%m%d")
        target_dir.mkdir(parents=True, exist_ok=True)
        for index, image in enumerate(images, start=1):
            uploaded = image["upload"]
            original_name = Path(str(uploaded.name or f"image-{index}")).name
            safe_stem = safe_filename_part(Path(original_name).stem, f"image-{index}")
            output_path = target_dir / f"{uuid.uuid4().hex}_{safe_stem}{image['suffix']}"
            paths.append(output_path)
            with output_path.open("xb") as target:
                for chunk in uploaded.chunks():
                    target.write(chunk)
            uploaded.seek(0)
            relative_path = str(output_path.relative_to(product_archive_file_root())).replace(os.sep, "/")
            urls.append(product_archive_file_url(relative_path))
    except OSError as exc:
        _cleanup_internal_product_create_images(paths)
        raise ProductCreateApiError(
            "IMAGE_STORE_FAILED",
            "产品图片保存失败，请稍后重试",
            status=503,
        ) from exc
    finally:
        for image in images:
            image["upload"].seek(0)
    return urls, paths


def _cleanup_internal_product_create_images(paths):
    for path in paths:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


@public_storage
def _internal_product_with_code(code, *, for_update=False):
    products = ProductArchiveProduct.objects.all()
    if for_update:
        products = products.select_for_update()
    return products.filter(kingdee_code=code).first()


@public_storage
def _internal_parameter_code_exists(code):
    # Codes remain global even though creation and validation use local tables.
    return (ProductArchiveParameter.objects.filter(code=code).exists()
            or ProductArchiveProductParameter.objects.filter(code=code).exists())


def _generated_unique_parameter_code():
    while True:
        code = f"PARA-{uuid.uuid4().hex.upper()}"
        if not _internal_parameter_code_exists(code):
            return code


def _internal_created_product_payload(product):
    from .views import product_to_dict

    source = product_to_dict(product, field_permissions=None)
    keys = (
        "id",
        "kingdeeCode",
        "name",
        "shortName",
        "model",
        "brand",
        "unit",
        "productDomain",
        "levelTwo",
        "category",
        "levelFour",
        "status",
        "lifecycle",
        "productAttribute",
        "configInfo",
        "packageInfo",
        "packageSize",
        "productSize",
        "grossWeight",
        "netWeight",
        "hasDebuggingFee",
        "debuggingFee",
        "hasInstallationFee",
        "installationFee",
        "customFields",
        "imageData",
        "detailImages",
        "otherImages",
        "optionalProductIds",
        "parameterOrder",
        "revision",
    )
    return {key: source.get(key) for key in keys if key in source}


def _internal_created_parameter_payload(parameter, parameter_type):
    return {
        "code": parameter.code,
        "type": parameter_type,
        "sourceParameterId": str(parameter.source_parameter_id or ""),
        "bid": parameter.bid,
        "tender": parameter.tender,
        "scheme": parameter.scheme,
        "tag": parameter.tag,
        "note": parameter.note,
    }


def _internal_product_create_replay(record):
    if not isinstance(record.response_payload, dict) or not record.response_payload:
        raise ProductCreateApiError(
            "IDEMPOTENCY_REQUEST_INCOMPLETE",
            "该幂等请求没有可重放的结果，请更换 Idempotency-Key 后重试",
            status=409,
        )
    response_payload = dict(record.response_payload)
    response_payload["idempotent"] = True
    return _json_response(response_payload)


def _create_internal_catalog_product(request):
    allowed_services = tuple(
        getattr(settings, "PRODUCT_ARCHIVE_PRODUCT_CREATE_ALLOWED_SERVICES", ())
    )
    if not allowed_services:
        return _json_response({
            "ok": False,
            "code": "PRODUCT_CREATE_API_NOT_CONFIGURED",
            "error": "产品新增接口尚未配置允许调用的内部服务",
        }, status=503)
    identity, denied = _require_catalog_access(
        request,
        allowed_services=allowed_services,
    )
    if denied is not None:
        return denied

    try:
        idempotency_key = _internal_product_create_idempotency_key(request)
        raw_payload = _internal_product_create_payload(request)
        slug = None
        if domain_storage_installed():
            raw_product = raw_payload.get('product')
            domain = raw_product.get('productDomain') if isinstance(raw_product, dict) else None
            slug = BY_NAME.get(domain.strip()) if isinstance(domain, str) else None
            if slug is None:
                raise ProductCreateApiError('INVALID_REQUEST', '产品必须归入已配置的固定产品域')
        with storage_scope(slug):
            normalized_payload = _normalize_internal_product_create_payload(request, payload=raw_payload)
        normalized_images = _internal_product_create_images(request)
    except ProductCreateApiError as exc:
        return _product_create_error_response(exc)
    except ValueError as exc:
        return _product_create_error_response(
            ProductCreateApiError("INVALID_REQUEST", str(exc))
        )

    request_hash = _internal_product_create_hash(
        normalized_payload,
        [image["manifest"] for image in normalized_images],
    )
    source_service = str(identity.get("serviceName") or "").strip()
    source_app_id = str(identity.get("appId") or "").strip()
    if not source_service or len(source_service) > 128 or len(source_app_id) > 128:
        return _product_create_error_response(ProductCreateApiError(
            "INVALID_INTERNAL_IDENTITY",
            "内部服务身份格式无效",
            status=403,
        ))

    stored_image_paths = []
    creation_succeeded = False
    try:
        with mutation_scope(local=True), transaction.atomic(), storage_scope(slug):
            create_request, request_created = (
                ProductArchiveInternalProductCreateRequest.objects
                .select_for_update()
                .get_or_create(
                    source_service=source_service,
                    idempotency_key=idempotency_key,
                    defaults={
                        "source_app_id": source_app_id,
                        "request_hash": request_hash,
                    },
                )
            )
            if not request_created:
                if create_request.request_hash != request_hash:
                    raise ProductCreateApiError(
                        "IDEMPOTENCY_CONFLICT",
                        "该 Idempotency-Key 已用于不同的请求数据",
                        status=409,
                    )
                return _internal_product_create_replay(create_request)

            product_payload = dict(normalized_payload["product"])
            _validate_internal_product_create_configuration(product_payload)
            existing_product = _internal_product_with_code(product_payload["kingdeeCode"], for_update=True)
            if existing_product is not None:
                raise ProductCreateApiError(
                    "KINGDEE_CODE_CONFLICT",
                    "金蝶代码已被其他产品使用，本接口不会覆盖已有产品",
                    status=409,
                    details={"productId": existing_product.pk},
                )

            from .views import (
                product_parameter_copy_code,
                product_parameter_to_dict,
                record_archive_mutation,
                refresh_product_parameter_preview,
                unfiltered_product_payload,
                upsert_product,
                upsert_product_parameter,
                validate_parameter_required_payload,
            )

            image_urls, stored_image_paths = _store_internal_product_create_images(normalized_images)
            if image_urls:
                product_payload["imageData"] = image_urls[0]
                product_payload["detailImages"] = image_urls[1:5]
                product_payload["otherImages"] = image_urls[5:]
            product = upsert_product(product_payload, auto_generate=True)
            saved_unique_parameters = []
            saved_shared_parameters = []
            parameter_order = []

            for row in normalized_payload["parameters"]["unique"]:
                parameter_code = row.get("code") or _generated_unique_parameter_code()
                if _internal_parameter_code_exists(parameter_code):
                    raise ProductCreateApiError(
                        "PARAMETER_CODE_CONFLICT",
                        f"参数编号已存在：{parameter_code}",
                        status=409,
                    )
                parameter_payload = {
                    **row,
                    "id": parameter_code,
                    "productId": product.pk,
                    "productIds": [product.pk],
                    "scope": "unique",
                    "parameterScope": "unique",
                }
                parameter_payload.pop("code", None)
                saved = upsert_product_parameter(parameter_payload, create_only=True)
                saved_unique_parameters.append(saved)
                parameter_order.append(saved.code)

            for row in normalized_payload["parameters"]["shared"]:
                source_code = row["sourceParameterId"]
                source_parameter = ProductArchiveParameter.objects.select_for_update().filter(
                    code=source_code,
                    deleted_at__isnull=True,
                ).first()
                if source_parameter is None:
                    raise ProductCreateApiError(
                        "SHARED_PARAMETER_NOT_FOUND",
                        f"共有参数不存在或已删除：{source_code}",
                        status=404,
                    )
                source_payload = {
                    "bid": source_parameter.bid,
                    "tender": source_parameter.tender,
                    "scheme": source_parameter.scheme,
                    "tag": source_parameter.tag,
                    "note": source_parameter.note,
                }
                try:
                    validate_parameter_required_payload(source_payload)
                except ValueError as exc:
                    raise ProductCreateApiError(
                        "SHARED_PARAMETER_INVALID",
                        f"共有参数 {source_code} 无法绑定：{exc}",
                    ) from exc
                saved = upsert_product_parameter({
                    **source_payload,
                    "id": product_parameter_copy_code(source_code, product.pk),
                    "productId": product.pk,
                    "productIds": [product.pk],
                    "sourceParameterId": source_code,
                    "scope": "shared",
                    "parameterScope": "shared",
                }, create_only=True)
                saved_shared_parameters.append(saved)
                parameter_order.append(saved.code)

            stored_product_payload = dict(product.payload or {})
            stored_product_payload["parameterOrder"] = parameter_order
            product.payload = stored_product_payload
            product.save(update_fields=["payload", "updated_at"])
            refresh_product_parameter_preview(product)

            request.auth_actor_user_id = source_service
            request.auth_actor_name = f"内部服务:{source_service}"
            for parameter in saved_unique_parameters:
                record_archive_mutation(
                    request,
                    "parameter",
                    parameter,
                    "内部接口新增独有参数",
                    after=product_parameter_to_dict(parameter),
                )
            for parameter in saved_shared_parameters:
                record_archive_mutation(
                    request,
                    "parameter",
                    parameter,
                    "内部接口绑定共有参数",
                    after=product_parameter_to_dict(parameter),
                )
            record_archive_mutation(
                request,
                "product",
                product,
                "内部接口新增产品档案",
                after=unfiltered_product_payload(product),
            )

            response_payload = {
                "ok": True,
                "schemaVersion": 1,
                "source": "product-archive",
                "idempotent": False,
                "product": _internal_created_product_payload(product),
                "parameters": {
                    "unique": [
                        _internal_created_parameter_payload(parameter, "unique")
                        for parameter in saved_unique_parameters
                    ],
                    "shared": [
                        _internal_created_parameter_payload(parameter, "shared")
                        for parameter in saved_shared_parameters
                    ],
                },
            }
            create_request.product = product
            create_request.response_payload = response_payload
            create_request.save(update_fields=[
                "product",
                "response_payload",
                "updated_at",
            ])
        creation_succeeded = True
    except ProductCreateApiError as exc:
        return _product_create_error_response(exc)
    except IntegrityError:
        replay = ProductArchiveInternalProductCreateRequest.objects.filter(
            source_service=source_service,
            idempotency_key=idempotency_key,
        ).first()
        if replay is not None:
            if replay.request_hash != request_hash:
                return _product_create_error_response(ProductCreateApiError(
                    "IDEMPOTENCY_CONFLICT",
                    "该 Idempotency-Key 已用于不同的请求数据",
                    status=409,
                ))
            try:
                return _internal_product_create_replay(replay)
            except ProductCreateApiError as exc:
                return _product_create_error_response(exc)
        existing_product = _internal_product_with_code(normalized_payload["product"]["kingdeeCode"])
        if existing_product is not None:
            return _product_create_error_response(ProductCreateApiError(
                "KINGDEE_CODE_CONFLICT",
                "金蝶代码已被其他产品使用，本接口不会覆盖已有产品",
                status=409,
                details={"productId": existing_product.pk},
            ))
        return _product_create_error_response(ProductCreateApiError(
            "PRODUCT_CREATE_CONFLICT",
            "产品或参数编号发生并发冲突，请使用新的 Idempotency-Key 重试",
            status=409,
        ))
    except ValueError as exc:
        return _product_create_error_response(
            ProductCreateApiError("INVALID_REQUEST", str(exc))
        )
    finally:
        if stored_image_paths and not creation_succeeded:
            _cleanup_internal_product_create_images(stored_image_paths)

    return _json_response(response_payload, status=201)


@csrf_exempt
def product_catalog_products(request):
    if request.method == "POST":
        return _create_internal_catalog_product(request)
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    identity, denied = _require_catalog_access(request)
    if denied is not None:
        return denied

    q = str(request.GET.get("q") or "").strip().casefold()
    product_domain = str(request.GET.get("productDomain") or "").strip()
    category_a = str(request.GET.get("categoryA") or "").strip()
    category_b = str(request.GET.get("categoryB") or "").strip()
    exclude_eliminated = _truthy(request.GET.get("excludeEliminated"))
    requested_product_ids = _product_ids(request.GET.get("productIds"))
    page = _positive_int(request.GET.get("page"), 1, maximum=100000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=200)
    profile = str(request.GET.get("profile") or "").strip().casefold()
    include_options = str(request.GET.get("includeOptions") or "true").strip().casefold() not in {
        "0", "false", "no", "off",
    }

    category_orders = _category_tree_sort_orders()
    base_products = _catalog_products_queryset(
        q=q,
        exclude_eliminated=exclude_eliminated,
        requested_product_ids=requested_product_ids,
    )
    if include_options:
        product_domains = _catalog_category_values(
            base_products,
            "product_domain",
            "未分类",
            sort_key=lambda value: (
                category_orders.get((value, "", ""), (1000, 1000, 1000))[0],
                value.casefold(),
            ),
        )
        category_a_source = _filter_catalog_category(
            base_products,
            "product_domain",
            product_domain,
            "未分类",
        )
        categories_a = _catalog_category_values(
            category_a_source,
            "level_two",
            "未分类",
            sort_key=lambda value: (
                category_orders.get((product_domain, value, ""), (1000, 1000, 1000))[1],
                value.casefold(),
            ),
        )
        category_b_source = _filter_catalog_category(
            category_a_source,
            "level_two",
            category_a,
            "未分类",
        )
        categories_b = _catalog_category_values(
            category_b_source,
            "category",
            "其他",
            sort_key=lambda value: (
                category_orders.get((product_domain, category_a, value), (1000, 1000, 1000))[2],
                value.casefold(),
            ),
        )
        category_rows = _catalog_category_rows()
    else:
        product_domains = []
        categories_a = []
        categories_b = []
        category_rows = []

    products = _filter_catalog_category(base_products, "product_domain", product_domain, "未分类")
    products = _filter_catalog_category(products, "level_two", category_a, "未分类")
    products = _filter_catalog_category(products, "category", category_b, "其他")
    products = _filter_catalog_category(products, "level_four", str(request.GET.get("levelFour") or "").strip(), "未分类")
    total = products.count()
    start = (page - 1) * page_size
    page_products = _ordered_catalog_products(products)[start:start + page_size]
    if profile != "competitive":
        parameters = ProductArchiveProductParameter.objects.filter(
            deleted_at__isnull=True,
        ).order_by("id")
        page_products = page_products.prefetch_related(
            Prefetch("archive_parameters", queryset=parameters),
        )
    page_products = list(page_products)
    if profile == "competitive":
        items = [
            _competitive_catalog_product_payload(product, category_orders)
            for product in page_products
        ]
    else:
        commodity_summaries = commodity_summary_map(page_products)
        items = [
            _catalog_product_payload(
                request,
                product,
                category_orders,
                commodity_summaries.get(product.pk),
                include_admin_prices=identity.get("serviceName") == "maijie-mall-backend",
            )
            for product in page_products
        ]
    return _json_response({
        "ok": True,
        "source": "product-archive",
        "items": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "productDomains": product_domains,
        "categoriesA": categories_a,
        "categoriesB": categories_b,
        "categories": category_rows,
    })


@csrf_exempt
def product_catalog_boms(request):
    if request.method != "GET":
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied

    requested_product_ids = _product_ids(request.GET.get("productIds"))
    requested_kingdee_codes = _text_values(request.GET.get("kingdeeCodes"))
    if not requested_product_ids and not requested_kingdee_codes:
        return _json_response({
            "ok": False,
            "code": "PRODUCT_IDENTITY_REQUIRED",
            "error": "productIds or kingdeeCodes is required",
        }, status=400)

    identity_query = Q()
    if requested_product_ids:
        identity_query |= Q(pk__in=requested_product_ids)
    if requested_kingdee_codes:
        identity_query |= Q(kingdee_code__in=requested_kingdee_codes)
    products = list(
        ProductArchiveProduct.objects
        .filter(identity_query, deleted_at__isnull=True)
        .order_by("id")
    )
    product_ids = [product.pk for product in products]
    from . import bom_split
    if bom_split.external(request):
        try:
            migrated = bom_split.internal_boms(product_ids)
        except bom_split.BomServiceUnavailable as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=503)
        items = [{"product": {"id": p.pk, "kingdeeCode": p.kingdee_code or "", "name": p.name,
                    "shortName": p.short_name, "model": p.model, "unit": p.unit},
                  "bom": migrated.get(p.pk, {}).get("bom")} for p in products]
        return _json_response({"ok": True, "source": "product-archive", "items": items, "total": len(items)})
    node_queryset = (
        ProductArchiveStandardBomNode.objects
        .select_related("material", "parent")
        .order_by("parent_id", "sort_order", "id")
    )
    boms = {
        bom.product_id: bom
        for bom in (
            ProductArchiveStandardBom.objects
            .filter(product_id__in=product_ids)
            # Product is a compatibility view after the split. PostgreSQL
            # cannot infer its other columns from GROUP BY product.id.
            .prefetch_related("product")
            .annotate(
                node_count=Count("nodes", distinct=True),
                top_level_count=Count(
                    "nodes",
                    filter=Q(nodes__parent__isnull=True),
                    distinct=True,
                ),
            )
            .prefetch_related(Prefetch("nodes", queryset=node_queryset))
        )
    }

    # Reuse the product archive's serializer so this read-only contract keeps
    # the same tree hierarchy and material fields as the standard BOM page.
    from .views import standard_bom_to_dict

    items = []
    for product in products:
        bom = boms.get(product.pk)
        bom_payload = standard_bom_to_dict(bom, include_structure=True) if bom else None
        if bom_payload is not None:
            bom_payload["canEdit"] = False
        items.append({
            "product": {
                "id": product.pk,
                "kingdeeCode": str(product.kingdee_code or "").strip(),
                "name": product.name,
                "shortName": product.short_name,
                "model": product.model,
                "unit": product.unit,
            },
            "bom": bom_payload,
        })
    return _json_response({
        "ok": True,
        "source": "product-archive",
        "items": items,
        "total": len(items),
    })


@csrf_exempt
def cable_catalog_product_image(request, product_id):
    if request.method not in {"GET", "HEAD"}:
        return _json_response({"ok": False, "error": "Method not allowed"}, status=405)
    _, denied = _require_catalog_access(request)
    if denied is not None:
        return denied
    product = get_object_or_404(
        ProductArchiveProduct,
        pk=product_id,
        deleted_at__isnull=True,
    )
    return _product_image_response(request, product)
