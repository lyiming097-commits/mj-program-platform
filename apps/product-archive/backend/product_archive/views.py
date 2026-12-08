import base64
import calendar
import hashlib
import csv
import io
import ipaddress
import json
import os
import re
import tempfile
import threading
import uuid
import zipfile
from collections import Counter
from datetime import date as date_type, datetime, timedelta
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal, InvalidOperation
from itertools import chain
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree
from xml.sax.saxutils import escape as xml_escape

from django.core.exceptions import RequestDataTooBig, SuspiciousFileOperation
from django.db import IntegrityError, connection, transaction
from django.db.models import (
    Case,
    CharField,
    Count,
    DecimalField,
    F,
    IntegerField,
    Max,
    Q,
    Value,
    When,
)
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Lower, Replace, Trim, Upper
from django.http import FileResponse, HttpResponse, JsonResponse, StreamingHttpResponse
from django.utils._os import safe_join
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt

from product_identity.org_client import (
    AuthOrgClientError,
    build_department_tree,
    get_auth_departments_snapshot,
    get_auth_organization_snapshot,
    get_auth_user_department_ids,
)

from .development_version_fields import DEVELOPMENT_VERSION_FIELD_DEFINITIONS, DEVELOPMENT_VERSION_FIELD_KEYS
from .domains.context import current_domain, public_storage, storage_scope
from .domains.parameter_storage import (
    legacy_shared_parameter_bindings,
    parameter_code_exists,
    product_parameter_detail_scope,
    remap_legacy_shared_parameter_source,
    visible_templates,
)
from .category_defaults import (
    DEFAULT_CATEGORY_NAME, category_nodes_by_key, is_default_category,
)

from .models import (
    BASE_BOM_WORKSHOP_PROCESS_OPTIONS,
    ProductArchiveBomPermission,
    ProductArchiveBomGroup,
    ProductArchiveBaseBomMaterial,
    ProductArchiveCategory,
    ProductArchiveCategoryTree,
    ProductArchiveCertificate,
    ProductArchiveCertificateProduct,
    ProductArchiveCommodityProduct,
    ProductArchiveConfigurationRevision,
    ProductArchiveDomainFieldConfig,
    ProductArchiveFieldDefinition,
    ProductArchiveFieldPermissionGroup,
    ProductArchiveHistory,
    ProductArchiveParameter,
    ProductArchivePriceFactorDefault,
    ProductArchivePriceReviewPreference,
    ProductArchiveProductListPreference,
    ProductArchiveBomPriceChange,
    ProductArchiveBomPriceReadState,
    ProductArchiveProductBomCombination,
    ProductArchiveProductBomCombinationItem,
    ProductArchiveProductOptionalGroup,
    ProductArchiveProductOptionalItem,
    ProductArchiveStandardBom,
    ProductArchiveStandardBomNode,
    ProductArchiveProductParameter,
    ProductArchiveProduct,
    ProductArchiveSensitiveWord,
)
from .bom_price_history import (
    bom_price_change_summaries,
    bom_price_change_summary,
    bom_price_change_note_to_dict,
    bom_price_change_to_dict,
    filter_unread_bom_price_change_products,
    normalized_bom_price_change_note,
    record_bom_price_change,
    record_bom_price_change_note,
)
from .commodity_service import (
    CommodityValidationError,
    apply_product_commodity_values,
    commodity_summary_map,
    product_commodity_payload,
    product_commodity_payload_map,
    replace_recycled_representative_product,
    validate_product_commodity_change,
)
from .image_cache import (
    cleanup_stale_product_image_variants,
    ensure_product_thumbnail,
    ensure_product_thumbnails,
    normalize_product_image_slot,
    normalize_product_image_variant,
    product_image_slots,
    product_image_slot_url,
    product_thumb_data_url,
    product_thumb_relative_path,
    product_thumb_url,
    read_image_bytes,
    render_product_image_variant_bytes,
    read_product_image_variant,
)
from .file_cleanup import cleanup_orphaned_archive_files
from .file_access import (
    PRODUCT_ARCHIVE_FILE_PUBLIC_PREFIX,
    canonical_file_url,
    canonicalize_local_file_urls,
    local_file_relative_path,
    product_archive_file_root as secure_product_archive_file_root,
    resolve_product_archive_file_path,
    refresh_local_file_urls,
    signed_file_request_is_valid,
    signed_file_url,
)
from .price_calculation import (
    COOPERATIVE_PRODUCT_DOMAIN,
    PRODUCT_AUTO_PRICE_RULES,
    with_calculated_product_auto_prices,
)

CERTIFICATE_TYPES = ("CCC证书", "检测报告", "节能证书")
PRODUCT_ARCHIVE_FILE_DIR = "product_archive"
PRODUCT_ARCHIVE_FILE_MAX_SIZE = 30 * 1024 * 1024
PRODUCT_ARCHIVE_VIDEO_MAX_SIZE = 40 * 1024 * 1024
PRODUCT_RESOURCE_NOT_PROVIDED = "不准备提供"
PRODUCT_FIELD_PERMISSION_HIDDEN = "hidden"
PRODUCT_FIELD_PERMISSION_READONLY = "readonly"
PRODUCT_FIELD_PERMISSION_EDIT = "edit"
PRODUCT_FIELD_PERMISSION_RANK = {
    PRODUCT_FIELD_PERMISSION_HIDDEN: 0,
    PRODUCT_FIELD_PERMISSION_READONLY: 1,
    PRODUCT_FIELD_PERMISSION_EDIT: 2,
}
PRODUCT_FIELD_PERMISSION_LABELS = {
    PRODUCT_FIELD_PERMISSION_HIDDEN: "无权限",
    PRODUCT_FIELD_PERMISSION_READONLY: "只读",
    PRODUCT_FIELD_PERMISSION_EDIT: "编辑",
}
PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME = "系统管理员"
PRODUCT_CREATE_DELETE_PERMISSION_KEY = "productCreateDelete"
PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY = "productViewManagement"
PRODUCT_MANAGED_DOMAIN_SCOPE_KEY = "managedDomains"
LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY = "managedCategories"
PRODUCT_DELETE_LINK_SNAPSHOT_KEY = "deletedProductLinkSnapshot"
SHARED_PARAMETER_DELETE_SNAPSHOT_KEY = "deletedSharedParameterBindingSnapshot"
PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY = "parameterPreviewRows"
PRODUCT_PARAMETER_PREVIEW_LIMIT = 3
PRODUCT_OPTIONAL_PRODUCT_LIMIT = 200
_PRODUCT_RELATION_PAYLOAD_UNSET = object()
PRODUCT_OPTIONAL_GROUP_LIMIT = 50
PRODUCT_OPTIONAL_GROUP_NAME_MAX_LENGTH = 128
PRODUCT_DETAIL_IMAGE_SLOT_COUNT = 4
PRODUCT_OTHER_IMAGE_LIMIT = 100
PRODUCT_OTHER_INFO_FIELD_ROWS = (
    ("hasDebuggingFee", "debuggingFee", "调试费"),
    ("hasInstallationFee", "installationFee", "安装费"),
)
PRODUCT_OTHER_INFO_MAX_AMOUNT = Decimal("999999999999")
PRODUCT_IMAGE_DOWNLOAD_MAX_TOTAL_BYTES = 512 * 1024 * 1024
PRODUCT_THUMBNAIL_BATCH_LIMIT = 100
PRODUCT_GALLERY_DERIVATIVE_PAYLOAD_KEYS = (
    "imageThumb",
    "imagePreview",
    "sizeImageThumb",
    "sizeImagePreview",
    "detailImageThumbs",
    "detailImagePreviews",
    "otherImageThumbs",
    "otherImagePreviews",
)
# Product identity lives only in the database primary key and the canonical
# ``kingdeeCode`` column. These transport aliases are stripped from the JSON
# payload so an old client cannot recreate a second product identity.
PRODUCT_IDENTITY_PAYLOAD_KEYS = (
    "id",
    "internalId",
    "code",
    "kingdeeCode",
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
    "kingdeeCodeConflict",
    "kingdeeCodeConflictReason",
    "kingdeeCodeConflictOwner",
)
REMOVED_PRODUCT_CATEGORY_NAME = "未分类"
PRODUCT_PERMISSION_CONFIGURATION_KEY = "product-field-permissions"
PRODUCT_CATEGORY_CONFIGURATION_KEY = "categories"
PRODUCT_BOM_GROUP_CONFIGURATION_KEY = "bom-groups"
PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY = "base-bom-maintenance"
PRODUCT_PRICE_FACTOR_DEFAULT_CONFIGURATION_KEY = "price-factor-defaults"
PRODUCT_LIST_PREFERENCE_MAX_HIDDEN_FIELDS = 500
PRODUCT_LIST_PREFERENCE_MAX_FIELD_KEY_LENGTH = 256
PRODUCT_PRICE_FACTOR_DEFAULT_FIELDS = (
    ("a0Factor", "a0_factor", "A0系数", Decimal("0.60")),
    ("a1Factor", "a1_factor", "A1系数", Decimal("0.90")),
    ("salespersonFactor", "salesperson_factor", "业务员系数", Decimal("1.00")),
    ("dealerFactor", "dealer_factor", "经销商系数", Decimal("0.70")),
    ("budgetFactor", "budget_factor", "预算系数", Decimal("1.00")),
    ("marketFactor", "market_factor", "市场参考系数", Decimal("0.70")),
)
_archive_file_reference_index = None
_archive_file_reference_index_lock = threading.RLock()
_PRODUCT_LIST_PARAMETER_PREVIEW_UNSET = object()
PRODUCT_AUTO_PRICE_FIELD_KEYS = {
    "priceInfo.a0Auto",
    "priceInfo.a1Auto",
    "priceInfo.salespersonAuto",
    "priceInfo.dealerAuto",
    "priceInfo.budgetAuto",
    "priceInfo.marketAuto",
}
REMOVED_PRODUCT_PRICE_INFO_KEYS = {
    "a0Approved",
    "salespersonApproved",
    "dealerApproved",
    "marketApproved",
}
PRODUCT_DOMAIN_SCOPED_MODULE_KEYS = {
    PRODUCT_CREATE_DELETE_PERMISSION_KEY,
    PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY,
}
PRODUCT_MODULE_PERMISSION_KEYS = {
    *PRODUCT_DOMAIN_SCOPED_MODULE_KEYS,
    "parameterInfo",
    "certificateInfo",
    "commodityInfo",
}
PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS = {
    "parameterInfo",
    "certificateInfo",
    "commodityInfo",
}


class ProductCategoryConflictError(ValueError):
    pass
PRODUCT_FIELD_PERMISSION_ALIAS_KEYS = {
    "imageData": (
        "imageThumb",
        "imagePreview",
        "detailImages",
        "detailImageThumbs",
        "detailImagePreviews",
        "otherImages",
        "otherImageThumbs",
        "otherImagePreviews",
    ),
    "sizeImage": (
        "sizeImageThumb",
        "sizeImagePreview",
    ),
    "categoryInfo": ("productDomain", "levelOne", "levelTwo", "category", "levelFour"),
    "parameterInfo": ("parameter.scheme", "parameter.tender", "parameter.bid", PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY),
    "optionalProducts": ("optionalProductIds", "optionalProducts", "optionalGroups"),
    "introductionVideo": ("introductionVideoSummary",),
    "testFiles": ("testFilesSummary",),
    "developmentFiles": ("developmentFilesSummary",),
}
# Keep the API order aligned with the price-maintenance table. Automatic
# prices are derived immediately before this projection is returned.
PRODUCT_LIST_PRICE_INFO_KEYS = (
    "bomPrice",
    "a0Factor",
    "a0Auto",
    "a1Factor",
    "a1Auto",
    "a1Approved",
    "salespersonFactor",
    "salespersonAuto",
    "dealerFactor",
    "dealerAuto",
    "budgetFactor",
    "budgetAuto",
    "marketFactor",
    "marketAuto",
    "bomLink",
    "costDescription",
)
PRICE_REVIEW_CONFIGURABLE_FIELD_KEYS = tuple(
    f"priceInfo.{key}"
    for key in PRODUCT_LIST_PRICE_INFO_KEYS
    if key not in {"bomLink", "costDescription"}
)
PRICE_REVIEW_CONFIGURABLE_FIELD_KEY_SET = set(PRICE_REVIEW_CONFIGURABLE_FIELD_KEYS)
PRODUCT_LIST_DOCUMENT_URL_KEYS = (
    "brochure",
    "render",
    "spec",
    "video",
    "productManual",
    "installManual",
    "manual",
)
PRODUCT_READONLY_FIELD_KEYS = PRODUCT_AUTO_PRICE_FIELD_KEYS | DEVELOPMENT_VERSION_FIELD_KEYS
PRODUCT_MATERIAL_FIELDS = {
    "testFiles": {"label": "测试文件", "group": "生产资料"},
    "developmentFiles": {"label": "开发资料", "group": "开发资料"},
}
PRODUCT_MATERIAL_MAX_FILES = 20

SYSTEM_PRODUCT_FIELD_DEFINITIONS = [
    *[{"key": key, "label": field["label"], "type": "attachments", "group": field["group"], "sortOrder": 405 + index}
      for index, (key, field) in enumerate(PRODUCT_MATERIAL_FIELDS.items())],
    *DEVELOPMENT_VERSION_FIELD_DEFINITIONS,
    {"key": "imageData", "label": "产品图片", "type": "image", "group": "基础资料", "sortOrder": 10},
    {"key": "shortName", "label": "产品简称", "type": "text", "group": "基础资料", "sortOrder": 20},
    {"key": "name", "label": "产品名称", "type": "text", "group": "基础资料", "sortOrder": 30},
    {"key": "model", "label": "规格型号", "type": "text", "group": "基础资料", "sortOrder": 40},
    {"key": "kingdeeCode", "label": "金蝶代码", "type": "text", "group": "基础资料", "sortOrder": 50},
    {"key": "unit", "label": "单位", "type": "text", "group": "基础资料", "sortOrder": 60},
    {"key": "brand", "label": "品牌", "type": "text", "group": "基础资料", "sortOrder": 70},
    {"key": "productAttribute", "label": "产品属性", "type": "select", "group": "基础资料", "sortOrder": 75},
    {"key": "categoryInfo", "label": "分类", "type": "module", "group": "分类", "sortOrder": 80},
    {"key": "status", "label": "产品状态", "type": "select", "group": "基础资料", "sortOrder": 100},
    {"key": "lifecycle", "label": "生命周期", "type": "select", "group": "基础资料", "sortOrder": 110},
    {"key": "sizeImage", "label": "尺寸图", "type": "image", "group": "尺寸包装", "sortOrder": 355},
    {"key": "packageInfo", "label": "包装方式", "type": "textarea", "group": "尺寸包装", "sortOrder": 360},
    {"key": "configInfo", "label": "配置信息", "type": "textarea", "group": "基础资料", "sortOrder": 130},
    {"key": "packageSize", "label": "包装尺寸(长*宽*高)", "type": "dimensions", "group": "尺寸包装", "sortOrder": 370},
    {"key": "productSize", "label": "产品尺寸(长*宽*高)", "type": "dimensions", "group": "尺寸包装", "sortOrder": 375},
    {"key": "grossWeight", "label": "产品毛重(kg)", "type": "number", "group": "尺寸包装", "sortOrder": 380},
    {"key": "netWeight", "label": "产品净重(kg)", "type": "number", "group": "尺寸包装", "sortOrder": 390},
    {"key": "optionalProducts", "label": "选配件", "type": "relation", "group": "基础资料", "sortOrder": 160},
    {"key": "priceInfo.bomPrice", "label": "BOM价格", "type": "number", "group": "价格信息", "sortOrder": 210},
    {"key": "priceInfo.a0Factor", "label": "A0系数", "type": "number", "group": "价格信息", "sortOrder": 220},
    {"key": "priceInfo.a1Factor", "label": "A1系数", "type": "number", "group": "价格信息", "sortOrder": 230},
    {"key": "priceInfo.salespersonFactor", "label": "业务员系数", "type": "number", "group": "价格信息", "sortOrder": 235},
    {"key": "priceInfo.dealerFactor", "label": "经销商系数", "type": "number", "group": "价格信息", "sortOrder": 240},
    {"key": "priceInfo.budgetFactor", "label": "预算系数", "type": "number", "group": "价格信息", "sortOrder": 245},
    {"key": "priceInfo.marketFactor", "label": "市场参考系数", "type": "number", "group": "价格信息", "sortOrder": 250},
    {"key": "priceInfo.a0Auto", "label": "A0参考价", "type": "number", "group": "价格信息", "sortOrder": 260},
    {"key": "priceInfo.a1Auto", "label": "A1参考价", "type": "number", "group": "价格信息", "sortOrder": 270},
    {"key": "priceInfo.salespersonAuto", "label": "业务员参考价", "type": "number", "group": "价格信息", "sortOrder": 275},
    {"key": "priceInfo.dealerAuto", "label": "经销商参考价", "type": "number", "group": "价格信息", "sortOrder": 280},
    {"key": "priceInfo.budgetAuto", "label": "预算参考价", "type": "number", "group": "价格信息", "sortOrder": 285},
    {"key": "priceInfo.marketAuto", "label": "市场参考价", "type": "number", "group": "价格信息", "sortOrder": 290},
    {"key": "priceInfo.a1Approved", "label": "A1手工价", "type": "number", "group": "价格信息", "sortOrder": 310},
    {"key": "priceInfo.bomLink", "label": "BOM链接", "type": "url", "group": "价格信息", "sortOrder": 340},
    {"key": "priceInfo.costDescription", "label": "成本说明", "type": "textarea", "group": "价格信息", "sortOrder": 350},
    {"key": "documentUrls.brochure", "label": "产品彩页", "type": "url", "group": "产品资料", "sortOrder": 310},
    {"key": "documentUrls.render", "label": "渲染图", "type": "url", "group": "产品资料", "sortOrder": 320},
    {"key": "documentUrls.spec", "label": "产品介绍", "type": "url", "group": "产品资料", "sortOrder": 330},
    {"key": "documentUrls.video", "label": "产品动画", "type": "url", "group": "产品资料", "sortOrder": 340},
    {"key": "introductionVideo", "label": "介绍视频", "type": "attachment", "group": "产品资料", "sortOrder": 350},
    {"key": "documentUrls.productManual", "label": "产品说明书", "type": "url", "group": "说明书", "sortOrder": 410},
    {"key": "documentUrls.installManual", "label": "安装调试说明书", "type": "url", "group": "说明书", "sortOrder": 420},
    {"key": "documentUrls.manual", "label": "使用说明书", "type": "url", "group": "说明书", "sortOrder": 430},
    {"key": "hasDebuggingFee", "label": "是否有调试费", "type": "boolean", "group": "其他信息", "sortOrder": 440},
    {"key": "debuggingFee", "label": "调试费", "type": "number", "group": "其他信息", "sortOrder": 450},
    {"key": "hasInstallationFee", "label": "是否有安装费", "type": "boolean", "group": "其他信息", "sortOrder": 460},
    {"key": "installationFee", "label": "安装费", "type": "number", "group": "其他信息", "sortOrder": 470},
    {"key": PRODUCT_CREATE_DELETE_PERMISSION_KEY, "label": "产品增删权限", "type": "module", "group": "产品操作", "sortOrder": 900},
    {"key": PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY, "label": "视图配置权限", "type": "module", "group": "产品操作", "sortOrder": 905},
    {"key": "parameterInfo", "label": "参数信息", "type": "module", "group": "模块权限", "sortOrder": 910},
    {"key": "certificateInfo", "label": "相关证书", "type": "module", "group": "模块权限", "sortOrder": 920},
    {"key": "commodityInfo", "label": "商品管理", "type": "module", "group": "模块权限", "sortOrder": 940},
]
SYSTEM_PRODUCT_FIELD_KEYS = {item["key"] for item in SYSTEM_PRODUCT_FIELD_DEFINITIONS}
PRODUCT_EXPORT_MAX_FIELDS = 200
PRODUCT_EXPORT_CATEGORY_FIELD_DEFINITIONS = (
    {
        "key": "productDomain",
        "label": "产品域",
        "type": "text",
        "group": "分类",
        "permissionKey": "categoryInfo",
    },
    {
        "key": "levelTwo",
        "label": "一级分类",
        "type": "text",
        "group": "分类",
        "permissionKey": "categoryInfo",
    },
    {
        "key": "category",
        "label": "二级分类",
        "type": "text",
        "group": "分类",
        "permissionKey": "categoryInfo",
    },
    {"key": "levelFour", "label": "三级分类", "type": "text", "group": "分类", "permissionKey": "categoryInfo"},
)


def json_response(data, status=200):
    return JsonResponse(data, status=status, safe=False, json_dumps_params={"ensure_ascii": False})


def parse_body(request):
    try:
        body = request.body
    except RequestDataTooBig:
        setattr(request, "_product_archive_body_too_large", True)
        return None
    if not body:
        return {}
    try:
        parsed = json.loads(
            body.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"非法数值：{value}")),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def bad_request(message, status=400):
    return json_response({"ok": False, "message": message, "error": message}, status=status)


def method_not_allowed():
    return json_response({"ok": False, "error": "请求方法不支持"}, status=405)


def text(value):
    return str(value or "").strip()


def product_id_text(value):
    """Return a product database PK as canonical decimal text.

    Product relationship lists are kept as text while they are being
    normalized in Python, but every value is validated against the integer
    primary key before it reaches a query or is persisted.
    """
    if value is None or isinstance(value, bool):
        return ""
    raw = text(value)
    if not raw:
        return ""
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return ""
    return str(parsed) if parsed > 0 else ""


def product_id_int(value, *, required=False):
    normalized = product_id_text(value)
    if not normalized:
        if required:
            raise ValueError("产品ID必须是正整数")
        return None
    return int(normalized)


def product_id_items(values):
    if isinstance(values, dict):
        return list(values.keys())
    if isinstance(values, (str, bytes)) or values is None:
        return []
    if isinstance(values, (list, tuple, set, frozenset)):
        return list(values)
    try:
        return list(values)
    except TypeError:
        return []


def product_id_ints(values):
    result = []
    seen = set()
    for value in product_id_items(values):
        normalized = product_id_text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(int(normalized))
    return result


def product_id_texts(values):
    return [str(value) for value in product_id_ints(values)]


def bounded_text(value, max_length, label, *, required=False):
    value_text = text(value)
    if required and not value_text:
        raise ValueError(f"{label}必填")
    if len(value_text) > max_length:
        raise ValueError(f"{label}不能超过{max_length}个字符")
    return value_text


def normalize_decimal_quantity(value, label="数量"):
    raw = text(value)
    if not raw:
        raw = "1"
    try:
        quantity = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not quantity.is_finite():
        raise ValueError(f"{label}必须是有效数字")
    if quantity <= 0:
        raise ValueError(f"{label}必须大于0")
    if quantity > Decimal("99999999"):
        raise ValueError(f"{label}不能超过99999999")
    if quantity.as_tuple().exponent < -4:
        raise ValueError(f"{label}最多保留4位小数")
    return quantity.quantize(Decimal("0.0001"))


def decimal_quantity_to_text(value):
    if value is None:
        return "1"
    try:
        normalized = Decimal(value).normalize()
    except (InvalidOperation, ValueError):
        return text(value) or "1"
    result = format(normalized, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def bounded_sort_order(value, default, label):
    raw_value = default if value is None or value == "" else value
    if isinstance(raw_value, bool):
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    if isinstance(raw_value, int):
        result = raw_value
    elif isinstance(raw_value, str) and re.fullmatch(r"[+-]?\d+", raw_value.strip()):
        result = int(raw_value.strip())
    else:
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    if result < 0 or result > 2147483647:
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    return result


def item_revision(item):
    updated_at = getattr(item, "updated_at", None)
    return updated_at.isoformat() if updated_at else ""


def revision_conflict_response(payload, item):
    expected = text((payload or {}).get("revision"))
    if not expected:
        return bad_request("缺少数据修订号，请刷新后重试", status=409)
    if expected != item_revision(item):
        return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
    return None


def required_revision_conflict_response(payload, item):
    return revision_conflict_response(payload, item)


def configuration_revision_value(key):
    state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(key=key, defaults={"revision": 1})
    return state.revision


def lock_configuration_state(key):
    state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(key=key, defaults={"revision": 1})
    return ProductArchiveConfigurationRevision.objects.select_for_update().get(pk=state.pk)


def lock_configuration_revision(payload, key):
    raw_revision = (payload or {}).get("revision")
    if isinstance(raw_revision, bool) or not isinstance(raw_revision, (int, str)):
        return None, bad_request("缺少配置修订号，请刷新后重试", status=409)
    revision_text = str(raw_revision).strip()
    if not re.fullmatch(r"\d+", revision_text):
        return None, bad_request("配置修订号无效，请刷新后重试", status=409)
    state = lock_configuration_state(key)
    if int(revision_text) != state.revision:
        return None, bad_request("配置已被其他用户修改，请刷新后重试", status=409)
    return state, None


def advance_configuration_revision(state):
    state.revision += 1
    state.save(update_fields=["revision", "updated_at"])
    return state.revision


def category_configuration_snapshot():
    # Category writers hold this same row lock. Read the tree and revision
    # together so a concurrent save cannot pair a new tree with an old revision.
    with transaction.atomic():
        state = lock_configuration_state(PRODUCT_CATEGORY_CONFIGURATION_KEY)
        return state.revision, current_category_tree_items()


def price_factor_default_record(*, for_update=False):
    defaults = {
        model_key: default_value
        for _payload_key, model_key, _label, default_value in PRODUCT_PRICE_FACTOR_DEFAULT_FIELDS
    }
    record, _ = ProductArchivePriceFactorDefault.objects.get_or_create(
        key="default",
        defaults=defaults,
    )
    if for_update:
        record = ProductArchivePriceFactorDefault.objects.select_for_update().get(pk=record.pk)
    return record


def decimal_to_json_number(value):
    value = Decimal(value)
    return int(value) if value == value.to_integral_value() else float(value)


def price_factor_default_values(record=None):
    record = record or price_factor_default_record()
    return {
        payload_key: decimal_to_json_number(getattr(record, model_key))
        for payload_key, model_key, _label, _default_value in PRODUCT_PRICE_FACTOR_DEFAULT_FIELDS
    }


def price_factor_defaults_payload(request=None, record=None, revision=None):
    record = record or price_factor_default_record()
    return {
        "factors": price_factor_default_values(record),
        "revision": revision if revision is not None else configuration_revision_value(
            PRODUCT_PRICE_FACTOR_DEFAULT_CONFIGURATION_KEY
        ),
        "canManage": request is None or request_is_product_archive_admin(request),
        "updatedAt": record.updated_at.isoformat() if record.updated_at else "",
        "updatedBy": text(record.updated_by),
    }


def normalize_price_factor_default(value, label):
    if value is None or isinstance(value, bool) or not str(value).strip():
        raise ValueError(f"{label}不能为空")
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not number.is_finite():
        raise ValueError(f"{label}必须是有效数字")
    if number <= 0 or number > Decimal("100"):
        raise ValueError(f"{label}必须大于0且不超过100")
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def apply_default_price_factors(data):
    result = dict(data or {})
    price_info = result.get("priceInfo")
    price_info = dict(price_info) if isinstance(price_info, dict) else {}
    defaults = price_factor_default_values()
    if product_domain_from_payload(result) == COOPERATIVE_PRODUCT_DOMAIN:
        defaults["a0Factor"] = 1
    for key, value in defaults.items():
        if key not in price_info or price_info.get(key) in (None, ""):
            price_info[key] = value
    result["priceInfo"] = price_info
    return result


def product_category_text(value):
    value_text = text(value)
    return "" if value_text == REMOVED_PRODUCT_CATEGORY_NAME else value_text


def product_domain_from_payload(payload):
    payload = payload if isinstance(payload, dict) else {}
    return product_category_text(payload.get("productDomain") or payload.get("levelOne"))


def list_value(value):
    return value if isinstance(value, list) else []


def string_list(value):
    result = []
    seen = set()
    for item in list_value(value):
        item_text = text(item)
        if item_text and item_text not in seen:
            seen.add(item_text)
        result.append(item_text)
    return result


def unique_text_list(value):
    result = []
    seen = set()
    for item in list_value(value):
        item_text = text(item)
        if not item_text or item_text in seen:
            continue
        seen.add(item_text)
        result.append(item_text)
    return result


def truthy_query_param(value):
    return text(value).lower() in {"1", "true", "yes", "y", "on"}


def truthy_value(value):
    if isinstance(value, bool):
        return value
    return text(value).lower() in {"1", "true", "yes", "y", "on"}


def paginated_queryset_payload(request, queryset, serializer, *, default_page_size=100):
    try:
        page = max(1, int(request.GET.get("page") or 1))
        page_size = max(1, min(500, int(request.GET.get("pageSize") or default_page_size)))
    except (TypeError, ValueError):
        raise ValueError("分页参数无效")
    total = queryset.count()
    start = (page - 1) * page_size
    items = serializer(queryset[start:start + page_size])
    return {
        "items": items,
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    }


def pagination_requested(request):
    return "page" in request.GET or "pageSize" in request.GET


def int_string_list(value):
    result = []
    seen = set()
    for item in list_value(value):
        item_text = text(item)
        if not item_text or item_text in seen:
            continue
        seen.add(item_text)
        result.append(item_text)
    return result


def timestamp_code(prefix):
    timestamp = int(timezone.now().timestamp() * 1000)
    return f"{prefix}-{timestamp}-{uuid.uuid4().hex[:12]}"


def product_archive_file_root():
    return secure_product_archive_file_root()


def safe_filename_part(value, default="file"):
    cleaned = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(value or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    return cleaned[:80] or default


def product_archive_upload_kind(value):
    kind = text(value)
    if kind in {"product-image", "product_image", "image"}:
        return "product-image"
    if kind in {"certificate-attachment", "certificate_attachment", "certificate", "material", "attachment"}:
        return "certificate-attachment"
    if kind == "product-video" or kind in PRODUCT_MATERIAL_FIELDS:
        return kind
    return ""


def uploaded_file_kind(file_name="", file_type="", header=b""):
    header = bytes(header or b"")
    if header.startswith(b"\x89PNG\r\n\x1a\n") or header.startswith(b"\xff\xd8\xff") or header[:6] in (b"GIF87a", b"GIF89a"):
        return "image"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image"
    if header.startswith(b"BM"):
        return "image"
    if header.startswith(b"%PDF-"):
        return "pdf"
    if len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12] in {b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"MSNV"}:
        return "video"
    if header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header[:256].lower():
        return "video"
    return ""


def uploaded_file_metadata(header):
    header = bytes(header or b"")
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if header[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif", "image/gif"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if header.startswith(b"BM"):
        return ".bmp", "image/bmp"
    if header.startswith(b"%PDF-"):
        return ".pdf", "application/pdf"
    if len(header) >= 12 and header[4:8] == b"ftyp" and header[8:12] in {b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"MSNV"}:
        return ".mp4", "video/mp4"
    if header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header[:256].lower():
        return ".webm", "video/webm"
    return "", "application/octet-stream"


def product_archive_file_url(relative_path):
    return signed_file_url(str(relative_path or "").replace(os.sep, "/"))


def product_archive_file_response(disk_path, filename, request=None):
    safe_inline_types = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".pdf": "application/pdf",
        ".mp4": "video/mp4",
        ".webm": "video/webm",
    }
    content_type = safe_inline_types.get(Path(filename).suffix.lower(), "application/octet-stream")
    if content_type.startswith("video/"):
        size = disk_path.stat().st_size
        range_header = request.headers.get("Range", "") if request else ""
        if range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match or (not match[1] and not match[2]):
                response = HttpResponse(status=416)
                response["Content-Range"] = f"bytes */{size}"
                return response
            if match[1]:
                start = int(match[1])
                end = min(int(match[2]), size - 1) if match[2] else size - 1
            else:
                suffix_length = int(match[2])
                start = max(0, size - suffix_length)
                end = size - 1
            if start >= size or start > end or size == 0 or (not match[1] and not int(match[2])):
                response = HttpResponse(status=416)
                response["Content-Range"] = f"bytes */{size}"
                return response

            def stream_range():
                remaining = end - start + 1
                with disk_path.open("rb") as source:
                    source.seek(start)
                    while remaining:
                        chunk = source.read(min(64 * 1024, remaining))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            response = StreamingHttpResponse(stream_range(), status=206, content_type=content_type)
            response["Content-Range"] = f"bytes {start}-{end}/{size}"
            response["Content-Length"] = end - start + 1
        else:
            response = FileResponse(disk_path.open("rb"), content_type=content_type)
        response["Accept-Ranges"] = "bytes"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response
    response = FileResponse(
        disk_path.open("rb"),
        as_attachment=content_type == "application/octet-stream",
        filename=filename,
        content_type=content_type,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def local_file_references(value):
    references = set()
    if isinstance(value, dict):
        for child in value.values():
            references.update(local_file_references(child))
    elif isinstance(value, list):
        for child in value:
            references.update(local_file_references(child))
    elif isinstance(value, str):
        relative_path = local_file_relative_path(value)
        if relative_path:
            references.add(relative_path)
    return references


@public_storage
def stored_archive_file_references():
    references = set()
    for payload in ProductArchiveProduct.objects.values_list("payload", flat=True).iterator():
        references.update(local_file_references(payload))
    for payload, preview_url in ProductArchiveCertificate.objects.values_list("payload", "preview_url").iterator():
        references.update(local_file_references(payload))
        references.update(local_file_references(preview_url))
    return references


def invalidate_archive_file_reference_index():
    global _archive_file_reference_index
    with _archive_file_reference_index_lock:
        _archive_file_reference_index = None


def add_archive_file_reference(index, relative_path, reference_type, code):
    path = text(relative_path)
    item_code = text(code)
    if not path or not item_code:
        return
    entry = index.setdefault(path, {"products": set(), "certificates": set()})
    entry[reference_type].add(item_code)


@public_storage
def build_archive_file_reference_index():
    index = {}
    product_rows = ProductArchiveProduct.objects.values_list("pk", "payload")
    for product_id, payload in product_rows.iterator():
        for relative_path in local_file_references(payload):
            add_archive_file_reference(index, relative_path, "products", product_id)
        thumb_relative_path = product_thumb_relative_path(type("ProductRef", (), {"pk": product_id, "payload": payload})())
        add_archive_file_reference(index, thumb_relative_path, "products", product_id)
    certificate_rows = ProductArchiveCertificate.objects.values_list("code", "payload", "preview_url")
    for code, payload, preview_url in certificate_rows.iterator():
        for relative_path in {
            *local_file_references(payload),
            *local_file_references(preview_url),
        }:
            add_archive_file_reference(index, relative_path, "certificates", code)
    return index


@public_storage
def archive_file_reference_signature():
    product_state = ProductArchiveProduct.objects.aggregate(count=Count("pk"), updated_at=Max("updated_at"))
    certificate_state = ProductArchiveCertificate.objects.aggregate(count=Count("pk"), updated_at=Max("updated_at"))
    return (
        product_state["count"] or 0,
        product_state["updated_at"],
        certificate_state["count"] or 0,
        certificate_state["updated_at"],
    )


def archive_file_reference_index():
    global _archive_file_reference_index
    signature = archive_file_reference_signature()
    with _archive_file_reference_index_lock:
        if (
            _archive_file_reference_index is None
            or _archive_file_reference_index.get("signature") != signature
        ):
            _archive_file_reference_index = {
                "signature": signature,
                "references": build_archive_file_reference_index(),
            }
        return _archive_file_reference_index["references"]


def product_material_owner(relative_path):
    parts = text(relative_path).split("/")
    if len(parts) != 5 or parts[0] != "product_materials" or parts[1] not in PRODUCT_MATERIAL_FIELDS:
        return None, ""
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(parts[2]), deleted_at__isnull=True).first()
    return product, parts[1]


def product_material_upload_access(request, product_id, field_key):
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
    if product is None:
        return None, bad_request("请先保存产品，再上传资料附件", status=400)
    if not product_in_managed_domain_scope(request, product):
        return None, bad_request("当前无权管理此产品", status=403)
    if not field_permission_is_editable(product_field_permissions_for_item(request, product), field_key):
        return None, bad_request("当前字段权限不允许修改此资料附件", status=403)
    return product, None


def product_archive_file_reference_access_allowed(request, relative_path):
    if relative_path.startswith("product_materials/"):
        product, field_key = product_material_owner(relative_path)
        if product is None or not product_in_managed_domain_scope(request, product):
            return False
        permissions = product_field_permissions_for_item(request, product)
        referenced = relative_path in local_file_references((product.payload or {}).get(field_key, []))
        return (field_permission_is_visible(permissions, field_key) if referenced
                else field_permission_is_editable(permissions, field_key))
    if relative_path.startswith("category_media/"):
        return False
    if request_has_unrestricted_product_access(request):
        return True
    references = archive_file_reference_index().get(text(relative_path))
    if not references:
        return (field_permission_is_editable(effective_product_field_permissions(request), "introductionVideo")
                if relative_path.startswith("product_videos/") else True)
    product_ids = references.get("products") or set()
    certificate_codes = references.get("certificates") or set()
    for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(product_ids)).iterator():
        permissions = product_field_permissions_for_item(request, product)
        field_key = "introductionVideo" if relative_path.startswith("product_videos/") else "imageData"
        if field_key == "introductionVideo":
            video = (product.payload or {}).get("introductionVideo")
            if not isinstance(video, dict) or local_file_relative_path(video.get("url")) != relative_path:
                continue
        if product_in_managed_domain_scope(request, product) and field_permission_is_visible(permissions, field_key):
            return True
    if relative_path.startswith("product_videos/"):
        return False
    if certificate_codes:
        permissions = effective_product_field_permissions(request)
        if permissions is None or field_permission_is_visible(permissions, "certificateInfo"):
            visible_codes = set(filter_certificate_queryset_by_managed_domains(
                ProductArchiveCertificate.objects.filter(
                    code__in=certificate_codes,
                ),
                request,
            ).values_list("code", flat=True))
            if visible_codes:
                return True
    return False


def cleanup_replaced_archive_files(before, after):
    candidates = local_file_references(before) - local_file_references(after)
    candidates = {
        relative_path for relative_path in candidates
        if relative_path.startswith(("product_images/", "certificate_attachments/", "product_videos/", "product_materials/"))
    }
    if not candidates:
        return
    file_root = product_archive_file_root()

    def cleanup_committed_files():
        # Domain handlers have an outer transaction. Keep old files until it
        # commits, and recheck every domain in case another record now uses one.
        from .domains.context import mutation_scope

        # The original transaction has released its locks. Fence new reference
        # writes until the final reference check and file removal finish.
        with mutation_scope(local=False):
            referenced = stored_archive_file_references()
            for relative_path in candidates - referenced:
                try:
                    disk_path = Path(safe_join(file_root, relative_path))
                    if disk_path.is_file():
                        disk_path.unlink()
                except (OSError, SuspiciousFileOperation):
                    continue

    # A cleanup failure must not turn a committed save into an error response.
    # Failed cleanup leaves the old file for the normal orphan collector.
    transaction.on_commit(cleanup_committed_files, robust=True)


def cleanup_stale_product_thumbnails(product):
    safe_code = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(product.pk)).strip("._") or "product"
    current_url = product_thumb_url(product)
    current_path = local_file_relative_path(current_url)
    thumb_dir = product_archive_file_root() / "product_thumbs"
    if not thumb_dir.is_dir():
        return
    for path in thumb_dir.glob(f"{safe_code}-*.jpg"):
        if current_path and path.as_posix().endswith(current_path):
            continue
        try:
            path.unlink()
        except OSError:
            continue


def request_user_id(request):
    return text(getattr(request, "auth_user_id", ""))


def request_actor_profile(request):
    user_id = text(getattr(request, "auth_actor_user_id", "") or request_user_id(request))
    actor_name = text(getattr(request, "auth_actor_name", ""))
    if not actor_name and user_id == request_user_id(request):
        actor_name = text(getattr(request, "auth_user_name", ""))
    return user_id, actor_name


def request_is_product_archive_admin(request):
    cache_attribute = "_product_archive_is_admin"
    user_id = request_user_id(request)
    identity_fingerprint = (
        user_id,
        getattr(request, "auth_can_use_system_admin", False) is True,
    )
    cached = getattr(request, cache_attribute, None)
    if (
        isinstance(cached, tuple)
        and len(cached) == 2
        and cached[0] == identity_fingerprint
    ):
        return bool(cached[1])
    if not user_id:
        setattr(request, cache_attribute, (identity_fingerprint, False))
        return False
    if getattr(request, "auth_can_use_system_admin", False) is True:
        setattr(request, cache_attribute, (identity_fingerprint, True))
        return True
    result = request_matches_product_archive_system_admin_group(request)
    setattr(request, cache_attribute, (identity_fingerprint, result))
    return result


def request_has_unrestricted_product_access(request):
    """A public/shared administrator is not an administrator of every domain."""
    if not request_is_product_archive_admin(request):
        return False
    if getattr(request, 'auth_can_use_system_admin', False) is True:
        return True
    from .domains.context import current_domain, installed
    return current_domain() is not None or not installed()


def request_is_product_domain_admin(request, domain_name):
    from .domains import BY_NAME
    from .domains.context import current_domain, installed, permission_scope
    slug = BY_NAME.get(domain_name)
    if not installed():
        return request_is_product_archive_admin(request)
    if not slug or (current_domain() is not None and current_domain() != slug):
        return False
    if current_domain() == slug:
        return request_is_product_archive_admin(request)
    with permission_scope(request, slug):
        return request_is_product_archive_admin(request)


def normalize_product_field_permission(value, field_key=""):
    value = text(value)
    permission = value if value in PRODUCT_FIELD_PERMISSION_RANK else PRODUCT_FIELD_PERMISSION_HIDDEN
    if field_key in PRODUCT_READONLY_FIELD_KEYS and permission == PRODUCT_FIELD_PERMISSION_EDIT:
        return PRODUCT_FIELD_PERMISSION_READONLY
    return permission


def normalize_product_attribute(value, *, strict=True):
    """Normalize the product-only classification independently of commodities."""
    raw = text(value)
    allowed = {
        item[0]
        for item in ProductArchiveProduct.PRODUCT_ATTRIBUTE_CHOICES
    }
    if raw in allowed:
        return raw
    if not raw and not strict:
        return ProductArchiveProduct.PRODUCT_ATTRIBUTE_NORMAL
    if strict:
        raise ValueError("产品属性无效")
    return ProductArchiveProduct.PRODUCT_ATTRIBUTE_NORMAL


def strongest_product_field_permission(values, fallback=PRODUCT_FIELD_PERMISSION_HIDDEN, field_key=""):
    permission = normalize_product_field_permission(fallback, field_key)
    for value in values:
        current = normalize_product_field_permission(value, field_key)
        if PRODUCT_FIELD_PERMISSION_RANK[current] > PRODUCT_FIELD_PERMISSION_RANK[permission]:
            permission = current
    return permission


def product_field_permission_from_source(source, key, fallback=PRODUCT_FIELD_PERMISSION_HIDDEN):
    source = source if isinstance(source, dict) else {}
    # ``code`` was the old permission key for the Kingdee field. Accept it
    # only while reading existing settings; all new responses and writes use
    # the unambiguous ``kingdeeCode`` key.
    legacy_key = "code" if key == "kingdeeCode" else ""
    if key == "parameterInfo":
        legacy_values = [
            source.get(alias_key)
            for alias_key in PRODUCT_FIELD_PERMISSION_ALIAS_KEYS.get(key, ())
            if source.get(alias_key) not in {None, ""}
        ]
        if legacy_values:
            direct_value = source.get(key)
            if direct_value not in {None, ""}:
                legacy_values.append(direct_value)
            return strongest_product_field_permission(legacy_values, fallback, key)
    if key in source and source.get(key) not in {None, ""}:
        return normalize_product_field_permission(source.get(key), key)
    if legacy_key and source.get(legacy_key) not in {None, ""}:
        return normalize_product_field_permission(source.get(legacy_key), key)
    alias_values = [
        source.get(alias_key)
        for alias_key in PRODUCT_FIELD_PERMISSION_ALIAS_KEYS.get(key, ())
        if source.get(alias_key) not in {None, ""}
    ]
    if alias_values:
        return strongest_product_field_permission(alias_values, fallback, key)
    return normalize_product_field_permission(fallback, key)


def product_field_definition_to_dict(item):
    payload = dict(item.payload or {})
    return {
        "key": item.key,
        "label": item.label,
        "type": item.field_type,
        "group": text(payload.get("group")) or "自定义字段",
        "isSystem": bool(item.is_system),
        "enabled": bool(item.enabled),
        "sortOrder": item.sort_order,
    }


def system_product_field_definition_to_dict(item):
    return {
        "key": item["key"],
        "label": item["label"],
        "type": item.get("type") or "text",
        "group": item.get("group") or "基础资料",
        "isSystem": True,
        "enabled": True,
        "sortOrder": int(item.get("sortOrder") or 0),
    }


def list_product_field_definitions():
    custom_fields = [
        product_field_definition_to_dict(item)
        for item in ProductArchiveFieldDefinition.objects.filter(enabled=True)
    ]
    fields_by_key = {item["key"]: item for item in map(system_product_field_definition_to_dict, SYSTEM_PRODUCT_FIELD_DEFINITIONS)}
    for item in custom_fields:
        if item["key"] in fields_by_key:
            continue
        fields_by_key[item["key"]] = item
    return sorted(fields_by_key.values(), key=lambda item: (item["sortOrder"], item["label"], item["key"]))


def product_export_field_definitions():
    """Return actual product values that may be selected for spreadsheet export."""
    result = []
    seen = set()
    for field in list_product_field_definitions():
        key = text(field.get("key"))
        if key == "categoryInfo":
            candidates = PRODUCT_EXPORT_CATEGORY_FIELD_DEFINITIONS
        elif key == "imageData" or field.get("type") in {"attachment", "attachments", "versionBranch"} or key in PRODUCT_MODULE_PERMISSION_KEYS:
            candidates = ()
        else:
            candidates = ({**field, "permissionKey": key},)
        for candidate in candidates:
            candidate_key = text(candidate.get("key"))
            if not candidate_key or candidate_key in seen:
                continue
            seen.add(candidate_key)
            result.append(dict(candidate))
    return result


def product_field_keys():
    return [item["key"] for item in list_product_field_definitions()]


def current_product_domain_names():
    names = []
    seen = set()
    for row in current_category_tree_items():
        name = product_category_text(row.get("name"))
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    for name in ProductArchiveProduct.objects.exclude(product_domain="").order_by().values_list("product_domain", flat=True).distinct():
        normalized = product_category_text(name)
        if normalized and normalized not in seen:
            seen.add(normalized)
            names.append(normalized)
    return names


def current_category_tree_domain_names():
    return [
        name for name in (
            product_category_text(row.get("name"))
            for row in current_category_tree_items()
        )
        if name
    ]


def normalize_domain_field_config_items(value, domains=None, field_keys=None):
    raw = value if isinstance(value, dict) else {}
    domains = list(domains if domains is not None else current_product_domain_names())
    field_keys = list(field_keys if field_keys is not None else product_field_keys())
    valid_field_keys = set(field_keys)
    result = {}
    for domain in domains:
        domain_name = product_category_text(domain)
        if not domain_name:
            continue
        source_exists = domain_name in raw
        source = raw.get(domain_name)
        enabled_keys = set(field_keys) if not source_exists else set()
        if isinstance(source, dict):
            enabled_keys = {key for key, enabled in source.items() if enabled}
        elif source_exists:
            enabled_keys = set(text(item) for item in list_value(source))
        result[domain_name] = [key for key in field_keys if key in enabled_keys and key in valid_field_keys]
    return result


def product_domain_field_config_keys(fields=None):
    fields = fields or list_product_field_definitions()
    return [item["key"] for item in fields if item.get("key") not in PRODUCT_MODULE_PERMISSION_KEYS]


def domain_field_config_items():
    item = ProductArchiveDomainFieldConfig.objects.filter(key="default").first()
    return dict(item.items or {}) if item is not None and isinstance(item.items, dict) else {}


def domain_field_config_payload(fields=None, context=None):
    if context is not None:
        fields = fields or context["fields"]
        field_keys = context["domain_field_keys"]
        domains = context["domain_names"]
        config = context["domain_config"]
        return {
            "domains": [{"id": name, "name": name} for name in domains],
            "enabledByDomain": {
                domain: {key: key in set(keys) for key in field_keys}
                for domain, keys in config.items()
            },
        }
    fields = fields or list_product_field_definitions()
    field_keys = product_domain_field_config_keys(fields)
    domains = current_product_domain_names()
    config = normalize_domain_field_config_items(domain_field_config_items(), domains, field_keys)
    return {
        "domains": [{"id": name, "name": name} for name in domains],
        "enabledByDomain": {
            domain: {key: key in set(keys) for key in field_keys}
            for domain, keys in config.items()
        },
    }


def save_domain_field_config(value, fields=None):
    # Field enablement is retired. Older clients may still send the obsolete
    # switches while saving ACLs; never let those switches hide fields again.
    ProductArchiveDomainFieldConfig.objects.update_or_create(
        key="default", defaults={"items": {}},
    )
    return {}


def enabled_product_field_keys_for_domain(product_domain, fields=None, context=None):
    domain = product_category_text(product_domain)
    if not domain:
        return None
    if context is not None:
        if domain not in context["raw_domain_config"]:
            return None
        return set(context["domain_config"].get(domain, []))
    fields = fields or list_product_field_definitions()
    field_keys = product_domain_field_config_keys(fields)
    raw_config = domain_field_config_items()
    if domain not in raw_config:
        return None
    config = normalize_domain_field_config_items(raw_config, current_product_domain_names(), field_keys)
    return set(config.get(domain, []))


def apply_domain_field_config_to_permissions(permissions, product_domain, fields=None, context=None):
    enabled_keys = enabled_product_field_keys_for_domain(product_domain, fields, context)
    if enabled_keys is None:
        return permissions
    result = dict(permissions or {})
    for key in list(result.keys()):
        if key in PRODUCT_MODULE_PERMISSION_KEYS:
            continue
        if key not in enabled_keys:
            result[key] = PRODUCT_FIELD_PERMISSION_HIDDEN
    return result


def normalize_product_field_key(value):
    key = text(value)
    if not key:
        return ""
    key = "".join(char for char in key if char.isalnum() or char in {"_", ".", "-"}).strip("._-")
    return "kingdeeCode" if key == "code" else key


def normalize_custom_product_field_payload(item, sort_order):
    label = bounded_text(item.get("label"), 128, "自定义字段名称", required=True)
    key = normalize_product_field_key(item.get("key"))
    if not key:
        key = normalize_product_field_key(f"custom_{label}")
    if not key.startswith("customFields."):
        key = f"customFields.{key}"
    key = bounded_text(key, 128, "自定义字段标识", required=True)
    if key in SYSTEM_PRODUCT_FIELD_KEYS:
        raise ValueError("自定义字段不能使用系统字段标识")
    return {
        "key": key,
        "label": label,
        "field_type": bounded_text(text(item.get("type")) or "text", 32, "自定义字段类型", required=True),
        "sort_order": bounded_sort_order(item.get("sortOrder"), sort_order, "自定义字段排序值"),
        "payload": {"group": text(item.get("group")) or "自定义字段"},
    }


def normalize_permission_scopes(value):
    raw = value if isinstance(value, dict) else {}

    def normalize_items(items, id_keys):
        result = []
        seen = set()
        for item in list_value(items):
            include_sub_departments = False
            if isinstance(item, dict):
                item_id = ""
                for key in id_keys:
                    item_id = text(item.get(key))
                    if item_id:
                        break
                item_name = text(item.get("name") or item.get("label"))
                include_sub_departments = truthy_value(
                    item.get("includeSubDepartments")
                    or item.get("include_sub_departments")
                    or item.get("includeChildren")
                    or item.get("include_children")
                )
            else:
                item_id = text(item)
                item_name = ""
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            payload = {"id": item_id, "name": item_name}
            if include_sub_departments and "deptId" in id_keys:
                payload["includeSubDepartments"] = True
            result.append(payload)
        return result

    return {
        "departments": normalize_items(raw.get("departments"), ("id", "deptId", "targetId")),
        "employees": normalize_items(raw.get("employees"), ("id", "userId", "targetId")),
        "excludedEmployees": normalize_items(raw.get("excludedEmployees"), ("id", "userId", "targetId")),
        PRODUCT_MANAGED_DOMAIN_SCOPE_KEY: normalize_items(
            raw.get(PRODUCT_MANAGED_DOMAIN_SCOPE_KEY) or raw.get(LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY),
            ("id", "domainId", "categoryId", "targetId"),
        ),
    }


def normalize_group_field_permissions(value):
    raw = value if isinstance(value, dict) else {}
    result = {}
    for key, permission in raw.items():
        field_key = normalize_product_field_key(key)
        if not field_key:
            continue
        result[field_key] = normalize_product_field_permission(permission, field_key)
    return result


def normalize_group_domain_field_permissions(value, domains=None, field_keys=None):
    raw = value if isinstance(value, dict) else {}
    domains = list(domains if domains is not None else current_product_domain_names())
    field_keys = list(field_keys if field_keys is not None else product_field_keys())
    result = {}
    for domain in domains:
        domain_name = product_category_text(domain)
        if not domain_name:
            continue
        result[domain_name] = {
            key: product_field_permission_from_source(raw.get(domain_name) if isinstance(raw.get(domain_name), dict) else {}, key)
            for key in field_keys
        }
    return result


def group_domain_field_permission_source(group, product_domain=None, field_keys=None):
    payload = group.payload if isinstance(group.payload, dict) else {}
    domain_permissions = payload.get("domainFieldPermissions") if isinstance(payload.get("domainFieldPermissions"), dict) else {}
    field_keys = field_keys or product_field_keys()
    global_permissions = normalize_group_field_permissions(group.field_permissions)
    for key in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS:
        values = [global_permissions.get(key, PRODUCT_FIELD_PERMISSION_HIDDEN)]
        for source in domain_permissions.values():
            if isinstance(source, dict):
                values.append(product_field_permission_from_source(source, key))
        global_permissions[key] = strongest_product_field_permission(values, PRODUCT_FIELD_PERMISSION_HIDDEN, key)
    domain_name = product_category_text(product_domain)
    if domain_name:
        source = domain_permissions.get(domain_name)
        if isinstance(source, dict):
            permissions = normalize_group_field_permissions(source)
            for key in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS:
                permissions[key] = global_permissions.get(key, PRODUCT_FIELD_PERMISSION_HIDDEN)
            return permissions
        if domain_permissions:
            return {
                key: global_permissions.get(key, PRODUCT_FIELD_PERMISSION_HIDDEN)
                for key in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS
            }
        return global_permissions

    merged = dict(global_permissions)
    for source in domain_permissions.values():
        if not isinstance(source, dict):
            continue
        source_permissions = normalize_group_field_permissions(source)
        for key in field_keys:
            if key in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS:
                continue
            merged[key] = strongest_product_field_permission(
                [merged.get(key, PRODUCT_FIELD_PERMISSION_HIDDEN), source_permissions.get(key, PRODUCT_FIELD_PERMISSION_HIDDEN)],
                PRODUCT_FIELD_PERMISSION_HIDDEN,
                key,
            )
    return merged


def group_domain_field_permissions_payload(group, domains=None, field_keys=None):
    domains = list(domains if domains is not None else current_product_domain_names())
    field_keys = list(field_keys if field_keys is not None else product_field_keys())
    payload = group.payload if isinstance(group.payload, dict) else {}
    domain_permissions = payload.get("domainFieldPermissions") if isinstance(payload.get("domainFieldPermissions"), dict) else {}
    result = {}
    for domain in domains:
        domain_name = product_category_text(domain)
        if not domain_name:
            continue
        source = domain_permissions.get(domain_name)
        if not isinstance(source, dict):
            source = {} if domain_permissions else (group.field_permissions if isinstance(group.field_permissions, dict) else {})
        result[domain_name] = {
            key: product_field_permission_from_source(source, key)
            for key in field_keys
        }
    return result


def product_permission_group_to_dict(group, fields=None, domains=None):
    fields = fields or list_product_field_definitions()
    field_keys = [item["key"] for item in fields]
    return {
        "id": str(group.id),
        "name": group.name,
        "enabled": bool(group.enabled),
        "scopes": normalize_permission_scopes(group.scopes),
        "fieldPermissions": normalize_group_field_permissions(group.field_permissions),
        "domainFieldPermissions": group_domain_field_permissions_payload(group, domains=domains, field_keys=field_keys),
        "sortOrder": group.sort_order,
        "createdBy": group.created_by,
        "updatedBy": group.updated_by,
        "updatedAt": group.updated_at.isoformat(),
    }


def list_product_permission_groups(fields=None, domains=None):
    fields = fields or list_product_field_definitions()
    domains = list(domains if domains is not None else current_product_domain_names())
    return [
        product_permission_group_to_dict(item, fields=fields, domains=domains)
        for item in ProductArchiveFieldPermissionGroup.objects.all()
    ]


def normalize_bom_group_scopes(value):
    scopes = normalize_permission_scopes(value)
    return {
        "departments": scopes["departments"],
        "employees": scopes["employees"],
    }


def normalize_bom_permission_scopes(value):
    raw = value if isinstance(value, dict) else {}
    scopes = normalize_bom_group_scopes(raw)
    excluded = normalize_permission_scopes({"employees": raw.get("excludedEmployees")})
    return {
        **scopes,
        "excludedEmployees": excluded["employees"],
    }


def bom_group_to_dict(group, *, include_scopes=True):
    data = {
        "id": str(group.id),
        "name": group.name,
        "sortOrder": group.sort_order,
        "createdBy": group.created_by,
        "updatedBy": group.updated_by,
        "updatedAt": group.updated_at.isoformat(),
    }
    if include_scopes:
        data["scopes"] = normalize_bom_group_scopes(group.scopes)
    else:
        data["scopes"] = {"departments": [], "employees": []}
    return data


def list_bom_groups():
    return [bom_group_to_dict(item) for item in ProductArchiveBomGroup.objects.all()]


def bom_group_matches_subject(group, subject, request=None):
    scopes = normalize_bom_group_scopes(group.scopes)
    return permission_scopes_match_subject(scopes, subject, request)


def permission_scopes_match_subject(scopes, subject, request=None):
    scopes = normalize_bom_group_scopes(scopes)
    user_id = subject["userId"]
    if user_id and any(item["id"] == user_id for item in scopes["employees"]):
        return True
    subject_department_ids = subject.get("departmentIds")
    if subject_department_ids and subject_department_ids.intersection(product_permission_department_scope_ids(scopes, request)):
        return True
    return False


def bom_permission_scopes_match_subject(scopes, subject, request=None):
    scopes = normalize_bom_permission_scopes(scopes)
    user_id = subject["userId"]
    if user_id and any(item["id"] == user_id for item in scopes["excludedEmployees"]):
        return False
    return permission_scopes_match_subject(scopes, subject, request)


def accessible_bom_groups_for_request(request):
    cache_attribute = "_product_archive_accessible_bom_groups"
    cached = getattr(request, cache_attribute, None)
    if isinstance(cached, list):
        return cached
    groups = list(ProductArchiveBomGroup.objects.all())
    if request_is_product_archive_admin(request):
        setattr(request, cache_attribute, groups)
        return groups
    subject = request_product_archive_subject(request, include_departments=True)
    result = [
        group
        for group in groups
        if bom_group_matches_subject(group, subject, request)
    ]
    setattr(request, cache_attribute, result)
    return result


def bom_group_settings_payload(request):
    can_manage = request_is_product_archive_admin(request)
    groups = list_bom_groups() if can_manage else [
        bom_group_to_dict(item, include_scopes=False)
        for item in accessible_bom_groups_for_request(request)
    ]
    return {
        "revision": configuration_revision_value(PRODUCT_BOM_GROUP_CONFIGURATION_KEY),
        "groups": groups,
        "canManage": can_manage,
    }


def bom_permission_record(*, lock=False):
    queryset = ProductArchiveBomPermission.objects
    if lock:
        queryset = queryset.select_for_update()
    record, _created = queryset.get_or_create(
        key="default",
        defaults={
            "administrator_scopes": normalize_bom_permission_scopes({}),
            "viewer_scopes": normalize_bom_permission_scopes({}),
        },
    )
    return record


def request_can_maintain_bom(request):
    from . import bom_split
    if bom_split.external(request):
        return bool(bom_split.browser_permissions(request).get("canMaintain"))
    cached = getattr(request, "_product_archive_can_maintain_bom", None)
    if cached is not None:
        return bool(cached)
    if request_is_product_archive_admin(request):
        setattr(request, "_product_archive_can_maintain_bom", True)
        return True
    record = ProductArchiveBomPermission.objects.filter(key="default").first()
    if record is None:
        setattr(request, "_product_archive_can_maintain_bom", False)
        return False
    subject = request_product_archive_subject(request, include_departments=True)
    allowed = bom_permission_scopes_match_subject(record.administrator_scopes, subject, request)
    setattr(request, "_product_archive_can_maintain_bom", allowed)
    return allowed


def request_can_view_bom(request):
    from . import bom_split
    if bom_split.external(request):
        return bool(bom_split.browser_permissions(request).get("canView"))
    cached = getattr(request, "_product_archive_can_view_bom", None)
    if cached is not None:
        return bool(cached)
    if request_can_maintain_bom(request):
        setattr(request, "_product_archive_can_view_bom", True)
        return True
    record = ProductArchiveBomPermission.objects.filter(key="default").first()
    if record is None:
        setattr(request, "_product_archive_can_view_bom", False)
        return False
    subject = request_product_archive_subject(request, include_departments=True)
    allowed = bom_permission_scopes_match_subject(record.viewer_scopes, subject, request)
    setattr(request, "_product_archive_can_view_bom", allowed)
    return allowed


def automatic_bom_administrator_scopes():
    departments = []
    employees = []
    seen_department_ids = set()
    seen_employee_ids = set()
    groups = ProductArchiveFieldPermissionGroup.objects.filter(
        enabled=True,
        name=PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
    )
    for group in groups:
        scopes = normalize_bom_group_scopes(group.scopes)
        for item in scopes["departments"]:
            if item["id"] not in seen_department_ids:
                departments.append(item)
                seen_department_ids.add(item["id"])
        for item in scopes["employees"]:
            if item["id"] not in seen_employee_ids:
                employees.append(item)
                seen_employee_ids.add(item["id"])
    return {"departments": departments, "employees": employees}


def bom_permission_settings_payload(request):
    from . import bom_split
    can_manage = request_is_product_archive_admin(request)
    record = bom_permission_record() if can_manage else ProductArchiveBomPermission.objects.filter(key="default").first()
    administrator_scopes = (
        normalize_bom_permission_scopes(record.administrator_scopes)
        if can_manage and record is not None
        else normalize_bom_permission_scopes({})
    )
    viewer_scopes = (
        normalize_bom_permission_scopes(record.viewer_scopes)
        if can_manage and record is not None
        else normalize_bom_permission_scopes({})
    )
    return {
        "revision": configuration_revision_value(PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY),
        "permissions": [
            {"key": "administrator", "name": "管理员", "scopes": administrator_scopes},
            {"key": "viewer", "name": "普通人员", "scopes": viewer_scopes},
        ],
        "automaticAdministratorScopes": automatic_bom_administrator_scopes() if can_manage else normalize_bom_group_scopes({}),
        "externalManagement": bom_split.external(request),
        "canManage": can_manage,
        "canMaintain": request_can_maintain_bom(request),
        "canView": request_can_view_bom(request),
        "updatedBy": record.updated_by if record is not None else "",
        "updatedAt": record.updated_at.isoformat() if record is not None else "",
    }


def validate_bom_group_scope_shape(group, *, label="BOM分组"):
    scopes = group.get("scopes")
    if scopes is None:
        scopes = group.get("sources")
    if scopes is None:
        return {}
    if not isinstance(scopes, dict):
        raise ValueError(f"{label}来源必须是对象")
    if scopes.get("roles"):
        raise ValueError(f"{label}不支持角色来源")
    for scope_key in ("departments", "employees"):
        if scope_key not in scopes:
            continue
        items = scopes.get(scope_key)
        if not isinstance(items, list):
            raise ValueError(f"{scope_key} 必须是数组")
        if len(items) > 200:
            raise ValueError(f"单个{label}来源不能超过200项")
        if any(not isinstance(item, dict) for item in items):
            raise ValueError(f"{scope_key} 数组中的每一项都必须是对象")
        id_keys = {
            "departments": ("id", "deptId", "targetId"),
            "employees": ("id", "userId", "targetId"),
        }[scope_key]
        scope_ids = []
        for item in items:
            item_id = next((text(item.get(key)) for key in id_keys if text(item.get(key))), "")
            if not item_id:
                raise ValueError(f"{scope_key} 中存在缺少编号的项目")
            scope_ids.append(item_id)
        if len(scope_ids) != len(set(scope_ids)):
            raise ValueError(f"{scope_key} 中存在重复项目")
    return scopes


def validate_bom_permission_scope_shape(scopes, *, label):
    if not isinstance(scopes, dict):
        raise ValueError(f"{label}人员配置必须是对象")
    validate_bom_group_scope_shape({"scopes": scopes}, label=label)
    excluded = scopes.get("excludedEmployees") or []
    if not isinstance(excluded, list):
        raise ValueError("excludedEmployees 必须是数组")
    if len(excluded) > 200:
        raise ValueError(f"单个{label}排除人员不能超过200项")
    excluded_ids = []
    for item in excluded:
        if not isinstance(item, dict):
            raise ValueError("excludedEmployees 数组中的每一项都必须是对象")
        item_id = text(item.get("id") or item.get("userId") or item.get("targetId"))
        if not item_id:
            raise ValueError("excludedEmployees 中存在缺少编号的项目")
        excluded_ids.append(item_id)
    if len(excluded_ids) != len(set(excluded_ids)):
        raise ValueError("excludedEmployees 中存在重复项目")
    employee_ids = {
        text(item.get("id") or item.get("userId") or item.get("targetId"))
        for item in scopes.get("employees") or []
    }
    if employee_ids.intersection(excluded_ids):
        raise ValueError(f"{label}中同一人员不能同时直接添加和排除")
    return scopes


def normalize_bom_group_payload_groups(groups):
    if len(groups) > 100:
        raise ValueError("BOM部门数量不能超过100个")
    normalized = []
    names = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            raise ValueError("groups 数组中的每一项都必须是对象")
        name = bounded_text(
            text(group.get("name")) or f"BOM部门{index + 1}",
            128,
            "BOM部门名称",
            required=True,
        )
        names.append(name.casefold())
        scopes = normalize_bom_group_scopes(validate_bom_group_scope_shape(group))
        normalized.append({
            "name": name,
            "scopes": scopes,
            "sortOrder": bounded_sort_order(group.get("sortOrder"), index, "BOM部门排序值"),
        })
    if len(names) != len(set(names)):
        raise ValueError("BOM部门名称不能重复")
    return normalized


def normalize_bom_permission_payload(payload):
    permissions = payload.get("permissions")
    if not isinstance(permissions, list):
        raise ValueError("BOM权限保存必须包含完整的 permissions 数组")
    definitions = {
        "administrator": "BOM管理员权限",
        "viewer": "BOM普通人员权限",
    }
    normalized = {}
    for permission in permissions:
        if not isinstance(permission, dict):
            raise ValueError("permissions 数组中的每一项都必须是对象")
        key = text(permission.get("key"))
        if key not in definitions:
            raise ValueError("BOM权限类型无效")
        if key in normalized:
            raise ValueError("BOM权限类型不能重复")
        scopes = permission.get("scopes")
        if scopes is None:
            scopes = {}
        normalized[key] = normalize_bom_permission_scopes(
            validate_bom_permission_scope_shape(scopes, label=definitions[key])
        )
    if set(normalized) != set(definitions):
        raise ValueError("BOM权限必须同时包含管理员和普通人员")
    return normalized


def request_product_archive_subject(request, include_departments=False):
    cache_attribute = "_product_archive_permission_subject"
    cached = getattr(request, cache_attribute, None)
    if isinstance(cached, dict) and (not include_departments or cached.get("departmentIds") is not None):
        return cached
    user_id = request_user_id(request)
    if not user_id:
        subject = {"userId": "", "departmentIds": set()}
        setattr(request, cache_attribute, subject)
        return subject
    supplied_department_ids = getattr(request, "auth_department_ids", None)
    if supplied_department_ids is None and include_departments:
        department_ids = get_auth_user_department_ids(user_id)
    elif supplied_department_ids is None:
        department_ids = None
    else:
        department_ids = {str(item).strip() for item in supplied_department_ids if str(item).strip()}
    subject = {"userId": user_id, "departmentIds": department_ids}
    setattr(request, cache_attribute, subject)
    return subject


def request_auth_department_descendants_by_parent(request):
    cache_attribute = "_product_archive_auth_department_descendants_by_parent"
    cached = getattr(request, cache_attribute, None)
    if isinstance(cached, dict):
        return cached
    department_rows, _org_revision = get_auth_departments_snapshot()
    children_by_parent = {}
    department_ids = set()
    for row in department_rows:
        if not isinstance(row, dict):
            continue
        department_id = text(row.get("deptId") or row.get("id"))
        if not department_id:
            continue
        department_ids.add(department_id)
        parent_id = text(row.get("parentDeptId") or row.get("parent_id") or row.get("parentId"))
        if parent_id and parent_id != department_id:
            children_by_parent.setdefault(parent_id, []).append(department_id)

    descendants_by_parent = {}

    def collect_descendants(department_id, visiting=None):
        visiting = set(visiting or set())
        if department_id in visiting:
            return set()
        visiting.add(department_id)
        result = set()
        for child_id in children_by_parent.get(department_id, []):
            if child_id in result:
                continue
            result.add(child_id)
            result.update(collect_descendants(child_id, visiting))
        return result

    for department_id in department_ids:
        descendants_by_parent[department_id] = collect_descendants(department_id)
    setattr(request, cache_attribute, descendants_by_parent)
    return descendants_by_parent


def product_permission_department_scope_ids(scopes, request=None):
    department_ids = set()
    include_sub_department_ids = []
    for item in scopes.get("departments") or []:
        item_id = text(item.get("id") if isinstance(item, dict) else item)
        if not item_id:
            continue
        department_ids.add(item_id)
        if isinstance(item, dict) and truthy_value(item.get("includeSubDepartments")):
            include_sub_department_ids.append(item_id)
    if include_sub_department_ids and request is not None:
        descendants_by_parent = request_auth_department_descendants_by_parent(request)
        for department_id in include_sub_department_ids:
            department_ids.update(descendants_by_parent.get(department_id) or set())
    return department_ids


def product_permission_group_matches_request(group, request):
    scopes = normalize_permission_scopes(group.scopes)
    user_id = request_user_id(request)
    if user_id and any(item["id"] == user_id for item in scopes["excludedEmployees"]):
        return False
    if user_id and any(item["id"] == user_id for item in scopes["employees"]):
        return True
    if not scopes["departments"]:
        return False
    subject = request_product_archive_subject(request, include_departments=True)
    department_ids = subject["departmentIds"]
    return bool(department_ids and department_ids.intersection(product_permission_department_scope_ids(scopes, request)))


def request_product_permission_context(request):
    cache_attribute = "_product_archive_permission_context"
    cached = getattr(request, cache_attribute, None)
    if isinstance(cached, dict):
        return cached

    fields = list_product_field_definitions()
    category_rows = current_category_tree_items()
    domain_names = []
    seen_names = set()
    category_by_id = {}
    category_by_name = {}
    for row in category_rows:
        category_id = text(row.get("id"))
        name = product_category_text(row.get("name"))
        if not name:
            continue
        if name not in seen_names:
            seen_names.add(name)
            domain_names.append(name)
        category_by_name[name] = name
        if category_id:
            category_by_id[category_id] = name
    stored_domain_names = ProductArchiveProduct.objects.exclude(product_domain="").order_by().values_list(
        "product_domain",
        flat=True,
    ).distinct()
    for value in stored_domain_names:
        name = product_category_text(value)
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        domain_names.append(name)
        category_by_name[name] = name

    field_keys = [item["key"] for item in fields]
    domain_field_keys = product_domain_field_config_keys(fields)
    raw_domain_config = domain_field_config_items()
    context = {
        "fields": fields,
        "field_keys": field_keys,
        "domain_names": domain_names,
        "category_by_id": category_by_id,
        "category_by_name": category_by_name,
        "domain_field_keys": domain_field_keys,
        "raw_domain_config": raw_domain_config,
        "domain_config": normalize_domain_field_config_items(
            raw_domain_config,
            domain_names,
            domain_field_keys,
        ),
        "effective_permissions": {},
        "active_groups": None,
    }
    setattr(request, cache_attribute, context)
    return context


def invalidate_request_product_permission_context(request):
    for attribute in (
        "_product_archive_permission_context",
        "_product_archive_managed_domain_names",
        "_product_archive_is_admin",
        "_product_archive_shared_permissions",
    ):
        if hasattr(request, attribute):
            delattr(request, attribute)


def product_domain_name_lookup(context=None):
    if context is not None:
        return (
            context["category_by_id"],
            context["category_by_name"],
            context["domain_names"],
        )
    by_id = {}
    by_name = {}
    names = []
    for row in current_category_tree_items():
        category_id = text(row.get("id"))
        name = product_category_text(row.get("name"))
        if not name:
            continue
        names.append(name)
        by_name[name] = name
        if category_id:
            by_id[category_id] = name
    for name in current_product_domain_names():
        if name not in by_name:
            names.append(name)
            by_name[name] = name
    return by_id, by_name, names


def active_product_permission_groups(context):
    groups = context.get("active_groups")
    if groups is None:
        groups = list(ProductArchiveFieldPermissionGroup.objects.filter(enabled=True))
        context["active_groups"] = groups
    return groups


def canonicalize_managed_domain_scope_items(items, domains_by_id=None):
    """Repair scopes whose category IDs changed while retaining tombstones."""
    domains_by_id = {
        text(domain_id): product_category_text(domain_name)
        for domain_id, domain_name in (domains_by_id or {}).items()
        if text(domain_id) and product_category_text(domain_name)
    }
    ids_by_name = {}
    for domain_id, domain_name in domains_by_id.items():
        ids_by_name.setdefault(domain_name, []).append(domain_id)
    result = []
    seen_ids = set()
    for item in list_value(items):
        if not isinstance(item, dict):
            continue
        original_id = text(item.get("id") or item.get("domainId") or item.get("categoryId") or item.get("targetId"))
        original_name = product_category_text(item.get("name") or item.get("label"))
        if not original_id:
            continue
        domain_id = original_id
        domain_name = domains_by_id.get(original_id, "")
        if not domain_name and original_name:
            matching_ids = ids_by_name.get(original_name) or []
            if len(matching_ids) == 1:
                domain_id = matching_ids[0]
                domain_name = domains_by_id[domain_id]
        if domain_id in seen_ids:
            continue
        seen_ids.add(domain_id)
        result.append({"id": domain_id, "name": domain_name or original_name})
    return result


def managed_domain_names_from_scope_items(items, category_by_id=None, category_by_name=None):
    category_by_id = category_by_id or {}
    category_by_name = category_by_name or {}
    result = []
    seen = set()
    for item in list_value(items):
        if not isinstance(item, dict):
            continue
        item_id = text(item.get("id") or item.get("categoryId") or item.get("targetId"))
        item_name = product_category_text(category_by_id.get(item_id))
        if not item_name and item_id in category_by_name:
            # Legacy records may have stored the domain name as their identifier.
            item_name = product_category_text(category_by_name[item_id])
        if not item_name or item_name in seen:
            continue
        seen.add(item_name)
        result.append(item_name)
    return result


def product_permission_group_domain_names(group, category_by_id=None, category_by_name=None, all_category_names=None):
    scopes = normalize_permission_scopes(group.scopes)
    managed_scope_items = scopes.get(PRODUCT_MANAGED_DOMAIN_SCOPE_KEY)
    names = managed_domain_names_from_scope_items(
        managed_scope_items,
        category_by_id,
        category_by_name,
    )
    return names if managed_scope_items else list(all_category_names or [])


def effective_product_managed_domain_names(request):
    from .domains import DOMAIN_MODULES
    from .domains.context import current_domain, installed, permission_scope
    if current_domain() is None and installed():
        if request_user_id(request) and getattr(request, 'auth_can_use_system_admin', False) is True:
            return None
        allowed = []
        for slug, name, _schema in DOMAIN_MODULES:
            with permission_scope(request, slug):
                if product_permission_has_visible_product_field(effective_product_field_permissions(request, name)):
                    allowed.append(name)
        return allowed
    cache_attribute = "_product_archive_managed_domain_names"
    if hasattr(request, cache_attribute):
        return getattr(request, cache_attribute)

    def cached(value):
        setattr(request, cache_attribute, value)
        return value

    if request_is_product_archive_admin(request):
        return cached(None)
    context = request_product_permission_context(request)
    active_groups = active_product_permission_groups(context)
    if not active_groups:
        return cached([])
    category_by_id, category_by_name, all_category_names = product_domain_name_lookup(context)
    fields = context["fields"]
    field_keys = context["field_keys"]
    allowed_names = set()
    for group in active_groups:
        if not product_permission_group_matches_request(group, request):
            continue
        group_domains = product_permission_group_domain_names(
            group,
            category_by_id,
            category_by_name,
            all_category_names,
        )
        for domain_name in group_domains:
            permissions = group_domain_field_permission_source(group, domain_name, field_keys)
            permissions = apply_domain_field_config_to_permissions(permissions, domain_name, fields, context)
            if product_permission_has_visible_product_field(permissions):
                allowed_names.add(domain_name)
    return cached([name for name in all_category_names if name in allowed_names])


def product_permission_has_visible_product_field(permissions):
    return any(
        key not in PRODUCT_DOMAIN_SCOPED_MODULE_KEYS
        and key not in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS
        and normalize_product_field_permission(permission, key) != PRODUCT_FIELD_PERMISSION_HIDDEN
        for key, permission in (permissions or {}).items()
    )


def product_permission_has_editable_product_field(permissions):
    return any(
        key not in PRODUCT_DOMAIN_SCOPED_MODULE_KEYS
        and key not in PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS
        and normalize_product_field_permission(permission, key) == PRODUCT_FIELD_PERMISSION_EDIT
        for key, permission in (permissions or {}).items()
    )


def product_in_managed_domain_scope(request, item):
    category_names = effective_product_managed_domain_names(request)
    if category_names is None:
        return True
    return product_category_text(getattr(item, "product_domain", "")) in set(category_names)


def payload_in_managed_domain_scope(request, payload):
    category_names = effective_product_managed_domain_names(request)
    if category_names is None:
        return True
    return product_domain_from_payload(payload) in set(category_names)


def filter_product_queryset_by_managed_domains(queryset, request):
    category_names = effective_product_managed_domain_names(request)
    if category_names is None:
        return queryset
    visible_category_names = [
        name for name in category_names
        if product_permission_has_visible_product_field(effective_product_field_permissions(request, name))
    ]
    if not visible_category_names:
        return queryset.none()
    return queryset.filter(product_domain__in=visible_category_names)


def filter_product_queryset_by_visible_field(queryset, request, field_key):
    domain_names = queryset.order_by().values_list("product_domain", flat=True).distinct()
    visible_domain_names = [
        domain_name
        for domain_name in domain_names
        if field_permission_is_visible(
            effective_product_field_permissions(request, domain_name),
            field_key,
        )
    ]
    if not visible_domain_names:
        return queryset.none()
    return queryset.filter(product_domain__in=visible_domain_names)


def filter_certificate_queryset_by_managed_domains(queryset, request):
    managed_domains = effective_product_managed_domain_names(request)
    if managed_domains is None:
        return queryset
    # After the certificate split the public compatibility view contains one
    # row per product domain.  Filtering through the legacy binding view is
    # insufficient for unbound certificates (which intentionally exist in
    # every domain) and can expose copies from domains the caller cannot
    # manage.  Use the stable identity table to select the physical owners.
    from .domains.context import current_domain
    from .domains.certificate_storage_v1 import installed as certificate_storage_installed
    if current_domain() is None and certificate_storage_installed():
        from .domains import BY_NAME
        managed_slugs = [BY_NAME.get(name, name) for name in managed_domains]
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM pa_identity.product_archive_certificate "
                "WHERE domain_slug = ANY(%s)",
                [managed_slugs],
            )
            certificate_ids = [row[0] for row in cursor.fetchall()]
        return queryset.filter(pk__in=certificate_ids)
    inaccessible_certificate_ids = ProductArchiveCertificateProduct.objects.exclude(
        product__product_domain__in=managed_domains,
    ).values_list("certificate_id", flat=True)
    return queryset.exclude(code__in=inaccessible_certificate_ids)


def require_product_managed_domain_access(request, item=None, payload=None):
    allowed = payload_in_managed_domain_scope(request, payload) if payload is not None else product_in_managed_domain_scope(request, item)
    if allowed:
        return None
    message = "当前无该产品管理范围"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def require_related_product_domain_access(request, product_ids):
    ids = product_id_texts(product_ids)
    if not ids or effective_product_managed_domain_names(request) is None:
        return None
    products_by_id = {
        str(product.pk): product
        for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(ids))
    }
    for product_id in ids:
        product = products_by_id.get(product_id)
        if product is None or not product_in_managed_domain_scope(request, product):
            message = "当前无关联产品的管理范围"
            return json_response({"ok": False, "error": message, "message": message}, status=403)
    return None


def request_matches_product_archive_system_admin_group(request):
    user_id = request_user_id(request)
    if not user_id:
        return False
    groups = ProductArchiveFieldPermissionGroup.objects.filter(
        enabled=True,
        name=PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
    )
    return any(product_permission_group_matches_request(group, request) for group in groups)


def effective_shared_module_permissions(request):
    """Shared libraries keep the original global authorization, independently of domains."""
    from .domains.context import permission_scope
    fingerprint = (request_user_id(request), getattr(request, 'auth_can_use_system_admin', False) is True)
    cached = getattr(request, '_product_archive_shared_permissions', None)
    if cached and cached[0] == fingerprint:
        return dict(cached[1])
    with permission_scope(request, None):
        keys = PRODUCT_GLOBAL_MODULE_PERMISSION_KEYS
        if request_is_product_archive_admin(request):
            permissions = {key: PRODUCT_FIELD_PERMISSION_EDIT for key in keys}
        else:
            permissions = {key: PRODUCT_FIELD_PERMISSION_HIDDEN for key in keys}
            for group in ProductArchiveFieldPermissionGroup.objects.filter(enabled=True):
                if product_permission_group_matches_request(group, request):
                    source = group_domain_field_permission_source(group, field_keys=list(keys))
                    for key in keys:
                        permissions[key] = strongest_product_field_permission([permissions[key], source.get(key)])
        request._product_archive_shared_permissions = (fingerprint, dict(permissions))
        return permissions


def effective_product_field_permissions(request, product_domain=None):
    from .domains.context import installed
    permissions = _effective_product_field_permissions(request, product_domain)
    if installed():
        permissions.update(effective_shared_module_permissions(request))
    return permissions


def _effective_product_field_permissions(request, product_domain=None):
    from .domains import BY_NAME
    from .domains.context import current_domain, installed, permission_scope
    category_name = product_category_text(product_domain)
    if category_name in BY_NAME and current_domain() is None and installed():
        with permission_scope(request, BY_NAME[category_name]):
            return effective_product_field_permissions(request, category_name)
    context = request_product_permission_context(request)
    cache_key = category_name or "__all__"
    cached_permissions = context["effective_permissions"].get(cache_key)
    if cached_permissions is not None:
        return dict(cached_permissions)
    fields = context["fields"]
    field_keys = context["field_keys"]
    default_edit_permissions = {
        key: PRODUCT_FIELD_PERMISSION_READONLY if key in PRODUCT_READONLY_FIELD_KEYS else PRODUCT_FIELD_PERMISSION_EDIT
        for key in field_keys
    }
    if not category_name:
        domain_names = context["domain_names"]
        if domain_names:
            merged = {key: PRODUCT_FIELD_PERMISSION_HIDDEN for key in field_keys}
            for domain_name in domain_names:
                domain_permissions = effective_product_field_permissions(request, domain_name)
                for key in field_keys:
                    permission = product_field_permission_from_source(domain_permissions, key)
                    if PRODUCT_FIELD_PERMISSION_RANK[permission] > PRODUCT_FIELD_PERMISSION_RANK[merged[key]]:
                        merged[key] = permission
            context["effective_permissions"][cache_key] = merged
            return dict(merged)
    if request_is_product_archive_admin(request):
        permissions = apply_domain_field_config_to_permissions(
            default_edit_permissions,
            product_domain,
            fields,
            context,
        )
        context["effective_permissions"][cache_key] = permissions
        return dict(permissions)

    active_groups = active_product_permission_groups(context)
    if not active_groups:
        permissions = {key: PRODUCT_FIELD_PERMISSION_HIDDEN for key in field_keys}
        context["effective_permissions"][cache_key] = permissions
        return dict(permissions)

    permissions = {key: PRODUCT_FIELD_PERMISSION_HIDDEN for key in field_keys}
    category_by_id, category_by_name, all_category_names = product_domain_name_lookup(context)
    for group in active_groups:
        if not product_permission_group_matches_request(group, request):
            continue
        if category_name and category_name not in set(product_permission_group_domain_names(
            group,
            category_by_id,
            category_by_name,
            all_category_names,
        )):
            continue
        group_permissions = group_domain_field_permission_source(group, category_name, field_keys)
        for key in field_keys:
            permission = product_field_permission_from_source(group_permissions, key)
            if PRODUCT_FIELD_PERMISSION_RANK[permission] > PRODUCT_FIELD_PERMISSION_RANK[permissions[key]]:
                permissions[key] = permission
    permissions = apply_domain_field_config_to_permissions(
        permissions,
        category_name,
        fields,
        context,
    )
    context["effective_permissions"][cache_key] = permissions
    return dict(permissions)


def effective_product_field_permissions_by_domain(request):
    context = request_product_permission_context(request)
    category_names = context["domain_names"]
    return {
        name: effective_product_field_permissions(request, name)
        for name in category_names
    }


def product_field_permission_payload(request):
    context = request_product_permission_context(request)
    revision = configuration_revision_value(PRODUCT_PERMISSION_CONFIGURATION_KEY)
    fields = context["fields"]
    effective = effective_product_field_permissions(request)
    return {
        "fields": fields,
        "materialFileFields": list(PRODUCT_MATERIAL_FIELDS),
        "groups": list_product_permission_groups(fields, context["domain_names"]) if request_is_product_archive_admin(request) else [],
        "effective": effective,
        "effectiveByDomain": effective_product_field_permissions_by_domain(request),
        "domainFieldConfig": domain_field_config_payload(fields, context),
        "labels": PRODUCT_FIELD_PERMISSION_LABELS,
        "canManage": request_is_product_archive_admin(request),
        "revision": revision,
        "supportsMemberExclusions": True,
    }


def field_permission_is_visible(permissions, key):
    return normalize_product_field_permission(permissions.get(key, PRODUCT_FIELD_PERMISSION_EDIT)) != PRODUCT_FIELD_PERMISSION_HIDDEN


def field_permission_is_editable(permissions, key):
    return normalize_product_field_permission(permissions.get(key, PRODUCT_FIELD_PERMISSION_EDIT)) == PRODUCT_FIELD_PERMISSION_EDIT


def require_product_create_delete_permission(request, action_label, product_domain=None):
    permissions = effective_product_field_permissions(request, product_domain)
    if field_permission_is_editable(permissions, PRODUCT_CREATE_DELETE_PERMISSION_KEY):
        return None
    message = f"当前无产品增删权限，无法{action_label}产品"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def require_product_category_edit_target(request, product_domain):
    permissions = effective_product_field_permissions(request, product_domain)
    if product_permission_has_editable_product_field(permissions):
        return None
    message = "当前无该产品域编辑权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def require_product_archive_module_visible(request, field_key, label):
    permissions = effective_product_field_permissions(request)
    if field_permission_is_visible(permissions, field_key):
        return None
    message = f"当前无{label}权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def require_product_archive_module_edit(request, field_key, label):
    permissions = effective_product_field_permissions(request)
    if field_permission_is_editable(permissions, field_key):
        return None
    message = f"当前无{label}管理权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def product_field_permission_payload_keys(key):
    normalized_key = normalize_product_field_key(key)
    return [normalized_key, *PRODUCT_FIELD_PERMISSION_ALIAS_KEYS.get(normalized_key, ())]


def nested_get(data, key):
    current = data
    for part in text(key).split("."):
        if not part:
            continue
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def nested_set(data, key, value):
    parts = [part for part in text(key).split(".") if part]
    if not parts:
        return
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = value


def nested_delete(data, key):
    parts = [part for part in text(key).split(".") if part]
    if not parts:
        return
    current = data
    for part in parts[:-1]:
        current = current.get(part) if isinstance(current, dict) else None
        if not isinstance(current, dict):
            return
    current.pop(parts[-1], None)


def unfiltered_product_payload(item):
    return canonicalize_local_file_urls(
        product_to_dict(item, field_permissions=None, include_optional_products=True)
    )


def apply_product_field_permissions_to_payload(data, field_permissions):
    if field_permissions is None:
        return data
    filtered = dict(data)
    parameter_preview_field_keys = {
        "parameter.scheme": "scheme",
        "parameter.tender": "tender",
        "parameter.bid": "bid",
    }
    for key, permission in field_permissions.items():
        if normalize_product_field_permission(permission) == PRODUCT_FIELD_PERMISSION_HIDDEN:
            for payload_key in product_field_permission_payload_keys(key):
                nested_delete(filtered, payload_key)
            if normalize_product_field_key(key) == "imageData":
                filtered.pop("imageThumb", None)
            preview_key = parameter_preview_field_keys.get(normalize_product_field_key(key))
            if preview_key and isinstance(filtered.get(PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY), list):
                filtered[PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY] = [
                    {field: value for field, value in row.items() if field != preview_key}
                    if isinstance(row, dict) else row
                    for row in filtered[PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY]
                ]
    custom_fields = filtered.get("customFields")
    if isinstance(custom_fields, dict):
        allowed_custom_keys = {
            key.split(".", 1)[1]
            for key, permission in field_permissions.items()
            if key.startswith("customFields.")
            and field_permission_is_visible(field_permissions, key)
            and "." in key
        }
        filtered["customFields"] = {
            key: value for key, value in custom_fields.items() if key in allowed_custom_keys
        }
    return filtered


def product_kingdee_code(item, payload=None):
    """Return the one canonical business code stored on the product row."""
    return text(getattr(item, "kingdee_code", ""))


def product_kingdee_code_search_q(keyword, relation_prefix=""):
    """Search only the canonical database column for a Kingdee code."""
    keyword = text(keyword)
    prefix = f"{relation_prefix}__" if relation_prefix else ""
    return Q(**{f"{prefix}kingdee_code__icontains": keyword})


def preserve_product_identity_payload_keys(data, item, field_permissions=None):
    result = dict(data or {})
    result.pop("internalId", None)
    result.pop("code", None)
    result.pop("databaseId", None)
    result.pop("productPk", None)
    result["id"] = item.pk
    if field_permissions is not None and not field_permission_is_visible(field_permissions, "kingdeeCode"):
        result.pop("kingdeeCode", None)
        return result
    result["kingdeeCode"] = product_kingdee_code(item)
    return result


def preserve_non_editable_product_fields(existing_item, payload, field_permissions):
    if field_permissions is None:
        return payload
    next_payload = dict(payload)
    if existing_item is None:
        create_identity_keys = {"productDomain", "levelOne"}
        for key, permission in field_permissions.items():
            if not field_permission_is_editable(field_permissions, key):
                for payload_key in product_field_permission_payload_keys(key):
                    if payload_key in create_identity_keys:
                        continue
                    nested_delete(next_payload, payload_key)
        return next_payload
    existing = unfiltered_product_payload(existing_item)
    for key, permission in field_permissions.items():
        if not field_permission_is_editable(field_permissions, key):
            for payload_key in product_field_permission_payload_keys(key):
                value = nested_get(existing, payload_key)
                if value is not None:
                    nested_set(next_payload, payload_key, value)
    if not field_permission_is_editable(field_permissions, "parameterInfo"):
        next_payload["parameterOrder"] = list_value(existing.get("parameterOrder"))
    return next_payload



def normalize_tags(value):
    raw_tags = value if isinstance(value, list) else str(value or "").replace("，", "、").replace(",", "、").split("、")
    seen = set()
    result = []
    for item in raw_tags:
        tag = text(item)
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def normalize_certificate_type(value):
    value = text(value)
    if not value:
        return ""
    if value in CERTIFICATE_TYPES:
        return value
    if value in {"产品认证", "强制认证", "CCC认证", "3C证书", "3C认证"}:
        return "CCC证书"
    if value in {"节能材料", "节能认证"}:
        return "节能证书"
    raise ValueError("证书类型不支持")


def merge_patch_payload(existing, patch):
    result = dict(existing or {})
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_patch_payload(result[key], value)
        else:
            result[key] = value
    return result


def normalize_resource_url(value, *, allow_image_data=False, allow_pdf_data=False):
    raw = text(value)
    if not raw:
        return ""
    if local_file_relative_path(raw):
        return canonical_file_url(raw)
    lowered = raw.lower()
    image_data_prefixes = (
        "data:image/png;base64,",
        "data:image/jpeg;base64,",
        "data:image/gif;base64,",
        "data:image/webp;base64,",
        "data:image/bmp;base64,",
    )
    if allow_image_data and lowered.startswith(image_data_prefixes):
        return raw
    if allow_pdf_data and lowered.startswith("data:application/pdf;base64,"):
        return raw
    parsed = urlsplit(raw)
    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        hostname = (parsed.hostname or "").strip().lower().rstrip(".")
        if hostname == "localhost" or hostname.endswith((".localhost", ".local")):
            raise ValueError("链接不能指向本机或内网地址")
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError("链接不能指向本机或内网地址")
        return raw
    raise ValueError("链接仅支持站内文件或 HTTP(S) 地址")


def normalize_optional_resource_url(value, *, allow_image_data=False, allow_pdf_data=False):
    """Normalize an optional product link while preserving its explicit empty state."""
    raw = text(value)
    if raw == PRODUCT_RESOURCE_NOT_PROVIDED:
        return PRODUCT_RESOURCE_NOT_PROVIDED
    return normalize_resource_url(
        raw,
        allow_image_data=allow_image_data,
        allow_pdf_data=allow_pdf_data,
    )


def normalize_product_introduction_video(value):
    if value in (None, "") or value == {}:
        return {}
    if not isinstance(value, dict):
        raise ValueError("介绍视频附件格式无效")
    relative_path = local_file_relative_path(value.get("url"))
    if not relative_path.startswith("product_videos/"):
        raise ValueError("介绍视频必须是已上传的视频附件")
    disk_path = resolve_product_archive_file_path(relative_path)
    if disk_path.suffix.lower() not in {".mp4", ".webm"} or not disk_path.is_file():
        raise ValueError("介绍视频附件不存在")
    size = disk_path.stat().st_size
    if size > PRODUCT_ARCHIVE_VIDEO_MAX_SIZE:
        raise ValueError("介绍视频不能超过40MB")
    filename = text(value.get("fileName")).replace("\\", "/").split("/")[-1][:160]
    return {
        "url": canonical_file_url(value.get("url")),
        "fileName": filename or disk_path.name,
        "fileType": "video/mp4" if disk_path.suffix.lower() == ".mp4" else "video/webm",
        "size": size,
    }


def normalize_product_measurement(value, label, *, max_value=Decimal("999999999999")):
    if value is None or isinstance(value, bool):
        raw = ""
    else:
        raw = str(value).strip()
    if not raw:
        return ""
    try:
        number = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not number.is_finite() or number < 0:
        raise ValueError(f"{label}不能小于0")
    if number > max_value:
        raise ValueError(f"{label}不能超过{max_value}")
    if number.as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    normalized = number.quantize(Decimal("0.000001")).normalize()
    result = format(normalized, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def normalize_product_dimensions(value, label, *, strict=True):
    empty = {"length": "", "width": "", "height": "", "volumeM3": ""}
    if value is None or value == "":
        return empty
    try:
        source = value
        if isinstance(source, str):
            parts = re.split(r"\s*[xX×*＊]\s*", source.strip())
            if len(parts) >= 3:
                source = {"length": parts[0], "width": parts[1], "height": parts[2]}
        if not isinstance(source, dict):
            raise ValueError(f"{label}格式无效")
        dimensions = {
            "length": normalize_product_measurement(source.get("length"), f"{label}长度"),
            "width": normalize_product_measurement(source.get("width"), f"{label}宽度"),
            "height": normalize_product_measurement(source.get("height"), f"{label}高度"),
        }
        volume = ""
        if all(dimensions.values()):
            volume_value = (
                Decimal(dimensions["length"])
                * Decimal(dimensions["width"])
                * Decimal(dimensions["height"])
                / Decimal("1000000")
            ).quantize(Decimal("0.01"), rounding=ROUND_UP)
            volume = format(volume_value.normalize(), "f")
            if "." in volume:
                volume = volume.rstrip("0").rstrip(".")
        return {**dimensions, "volumeM3": volume}
    except (InvalidOperation, ValueError):
        if strict:
            raise
        return empty


def normalize_product_package_size(value, *, strict=True):
    return normalize_product_dimensions(value, "包装", strict=strict)


def normalize_product_size(value, *, strict=True):
    return normalize_product_dimensions(value, "产品", strict=strict)


def normalize_product_weight(value, label, *, strict=True):
    try:
        return normalize_product_measurement(value, label)
    except ValueError:
        if strict:
            raise
        return ""


def normalize_product_gross_weight(value, *, strict=True):
    return normalize_product_weight(value, "产品毛重", strict=strict)


def normalize_product_net_weight(value, *, strict=True):
    return normalize_product_weight(value, "产品净重", strict=strict)


def normalize_product_fee_presence(value, label, *, strict=True):
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return False
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        if value == 1:
            return True
        if value == 0:
            return False
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "y", "是", "有"}:
        return True
    if normalized in {"0", "false", "no", "n", "否", "无"}:
        return False
    if strict:
        raise ValueError(f"是否有{label}必须选择是或否")
    return False


def normalize_product_fee_amount(value, label, *, strict=True):
    if value is None or value == "" or isinstance(value, bool):
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    try:
        amount = Decimal(raw)
        if not amount.is_finite():
            raise ValueError(f"{label}必须是有效数字")
        if amount < 0:
            raise ValueError(f"{label}不能小于0")
        if amount > PRODUCT_OTHER_INFO_MAX_AMOUNT:
            raise ValueError(f"{label}不能超过{PRODUCT_OTHER_INFO_MAX_AMOUNT}")
        normalized = amount.normalize()
        if normalized and normalized.as_tuple().exponent < -2:
            raise ValueError(f"{label}最多保留2位小数")
        result = format(normalized, "f")
        return result.rstrip("0").rstrip(".") if "." in result else result
    except (InvalidOperation, ValueError) as exc:
        if strict:
            if isinstance(exc, ValueError):
                raise
            raise ValueError(f"{label}必须是有效数字") from None
        return ""


def normalize_product_other_info(data, *, strict=True):
    normalized = dict(data or {})
    for presence_key, amount_key, label in PRODUCT_OTHER_INFO_FIELD_ROWS:
        has_fee = normalize_product_fee_presence(
            normalized.get(presence_key),
            label,
            strict=strict,
        )
        normalized[presence_key] = has_fee
        normalized[amount_key] = (
            normalize_product_fee_amount(normalized.get(amount_key), label, strict=strict)
            if has_fee
            else ""
        )
    return normalized


def normalize_product_material_files(value, field_key, product_id):
    label = PRODUCT_MATERIAL_FIELDS[field_key]["label"]
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > PRODUCT_MATERIAL_MAX_FILES:
        raise ValueError(f"{label}最多支持{PRODUCT_MATERIAL_MAX_FILES}个附件")
    result, seen = [], set()
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError(f"{label}附件格式无效")
        relative_path = local_file_relative_path(entry.get("url"))
        if not product_id or not relative_path.startswith(f"product_materials/{field_key}/{product_id}/"):
            raise ValueError(f"{label}必须使用当前产品上传的附件")
        disk_path = resolve_product_archive_file_path(relative_path)
        if not disk_path.is_file():
            raise ValueError(f"{label}附件不存在，请重新上传")
        size = disk_path.stat().st_size
        if size > PRODUCT_ARCHIVE_FILE_MAX_SIZE:
            raise ValueError(f"{label}单个附件不能超过30MB")
        if relative_path in seen:
            continue
        seen.add(relative_path)
        filename = text(entry.get("fileName")).replace("\\", "/").split("/")[-1][:160]
        result.append({"url": canonical_file_url(entry.get("url")), "fileName": filename or disk_path.name,
                       "fileType": "application/octet-stream", "size": size})
    return result


def normalize_product_resource_urls(payload, *, product_id=None):
    data = normalize_product_other_info(
        canonicalize_local_file_urls(dict(payload or {})),
    )
    for key in PRODUCT_GALLERY_DERIVATIVE_PAYLOAD_KEYS:
        data.pop(key, None)
    # Related product display rows are a response-only projection. Never
    # persist a client-supplied name/model snapshot as the source of truth.
    data.pop("developmentVersions", None)
    for key in DEVELOPMENT_VERSION_FIELD_KEYS:
        data.pop(key, None)
    data.pop("optionalProducts", None)
    data.pop("optionalGroups", None)
    data.pop("optional_groups", None)
    if "imageData" in data:
        data["imageData"] = normalize_resource_url(data.get("imageData"), allow_image_data=True)
    for field_key in PRODUCT_MATERIAL_FIELDS:
        data.pop(f"{field_key}Summary", None)
        if field_key in data:
            data[field_key] = normalize_product_material_files(data[field_key], field_key, product_id)
    if "introductionVideo" in data:
        data["introductionVideo"] = normalize_product_introduction_video(data["introductionVideo"])
    if "sizeImage" in data:
        data["sizeImage"] = normalize_resource_url(data.get("sizeImage"), allow_image_data=True)
    if "detailImages" in data:
        raw_detail_images = list_value(data.get("detailImages"))[:PRODUCT_DETAIL_IMAGE_SLOT_COUNT]
        data["detailImages"] = [
            normalize_resource_url(
                raw_detail_images[index] if index < len(raw_detail_images) else "",
                allow_image_data=True,
            )
            for index in range(PRODUCT_DETAIL_IMAGE_SLOT_COUNT)
        ]
    if "otherImages" in data:
        normalized_other_images = []
        seen_other_images = set()
        for value in list_value(data.get("otherImages"))[:PRODUCT_OTHER_IMAGE_LIMIT]:
            normalized_url = normalize_resource_url(value, allow_image_data=True)
            if not normalized_url or normalized_url in seen_other_images:
                continue
            seen_other_images.add(normalized_url)
            normalized_other_images.append(normalized_url)
        data["otherImages"] = normalized_other_images
    if "packageSize" in data:
        data["packageSize"] = normalize_product_package_size(data.get("packageSize"))
    if "productSize" in data:
        data["productSize"] = normalize_product_size(data.get("productSize"))
    if "grossWeight" in data:
        data["grossWeight"] = normalize_product_gross_weight(data.get("grossWeight"))
    if "netWeight" in data:
        data["netWeight"] = normalize_product_net_weight(data.get("netWeight"))
    document_urls = data.get("documentUrls")
    if isinstance(document_urls, dict):
        data["documentUrls"] = {
            key: normalize_optional_resource_url(value)
            for key, value in document_urls.items()
        }
    price_info = data.get("priceInfo")
    if isinstance(price_info, dict):
        normalized_price_info = dict(price_info)
        # Reject the retired import-only key, including from older clients.
        normalized_price_info.pop("a0Base", None)
        # Automatic prices are derived values. Do not persist values supplied
        # by a client or carry forward stale values from an older payload.
        for automatic_key, _, _ in PRODUCT_AUTO_PRICE_RULES:
            normalized_price_info.pop(automatic_key, None)
        for removed_key in REMOVED_PRODUCT_PRICE_INFO_KEYS:
            normalized_price_info.pop(removed_key, None)
        if "bomLink" in normalized_price_info:
            normalized_price_info["bomLink"] = normalize_optional_resource_url(normalized_price_info.get("bomLink"))
        if "costDescription" in normalized_price_info:
            normalized_price_info["costDescription"] = bounded_text(
                normalized_price_info.get("costDescription"),
                10000,
                "成本说明",
            )
        data["priceInfo"] = normalized_price_info
    custom_fields = data.get("customFields")
    if isinstance(custom_fields, dict):
        allowed_custom_keys = {
            field["key"].split(".", 1)[1]
            for field in list_product_field_definitions()
            if field["key"].startswith("customFields.") and "." in field["key"]
        }
        data["customFields"] = {
            key: value for key, value in custom_fields.items() if key in allowed_custom_keys
        }
    return data


def optional_product_ids_from_value(value):
    """Accept product ids and response-shaped product rows."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("选配件必须是数组")
    values = []
    for item in value:
        if isinstance(item, dict):
            values.append(
                item.get("productId")
                or item.get("optionProductId")
                or item.get("product_id")
                or item.get("option_product_id")
                or item.get("id")
            )
        else:
            values.append(item)
    invalid_ids = [text(item) for item in values if text(item) and product_id_int(item) is None]
    if invalid_ids:
        raise ValueError(f"选配件产品ID必须是正整数：{', '.join(invalid_ids[:5])}")
    return product_id_texts(values)


def normalize_optional_product_ids(value, owner_id=""):
    raw_ids = optional_product_ids_from_value(value)
    owner_id = product_id_text(owner_id)
    if owner_id:
        raw_ids = [product_id for product_id in raw_ids if product_id != owner_id]
    if len(raw_ids) > PRODUCT_OPTIONAL_PRODUCT_LIMIT:
        raise ValueError(f"选配件最多选择{PRODUCT_OPTIONAL_PRODUCT_LIMIT}个产品")
    return raw_ids


OPTIONAL_SELECTION_TYPE_ALIASES = {
    "single": "single",
    "single_select": "single",
    "单选": "single",
    "multiple": "multiple",
    "multi": "multiple",
    "multiple_select": "multiple",
    "多选": "multiple",
}


def normalize_optional_selection_type(value):
    raw = text(value).lower()
    if not raw:
        return ProductArchiveProductOptionalGroup.SELECTION_MULTIPLE
    normalized = OPTIONAL_SELECTION_TYPE_ALIASES.get(raw)
    if normalized is None:
        raise ValueError("选配组选择方式只能是单选或多选")
    return normalized


def normalize_optional_required(value):
    if isinstance(value, bool):
        return value
    if value in (None, ""):
        return False
    normalized = text(value).lower()
    if normalized in {"1", "true", "yes", "y", "是", "必选"}:
        return True
    if normalized in {"0", "false", "no", "n", "否", "非必选"}:
        return False
    raise ValueError("是否必选必须是布尔值")


def optional_group_items_value(group):
    if not isinstance(group, dict):
        return None
    for key in ("items", "products", "options"):
        if key in group:
            return group.get(key)
    return None


def optional_group_item_product_id(item):
    if isinstance(item, dict):
        for key in ("productId", "optionProductId", "product_id", "option_product_id", "id"):
            if key in item:
                return item.get(key)
        return ""
    return item


def normalize_optional_group_specs(value, owner_id=""):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("选配组必须是数组")
    if len(value) > PRODUCT_OPTIONAL_GROUP_LIMIT:
        raise ValueError(f"选配组最多设置{PRODUCT_OPTIONAL_GROUP_LIMIT}组")

    owner_id = product_id_text(owner_id)
    result = []
    seen_group_names = set()
    total_items = 0
    for group_index, raw_group in enumerate(value):
        if not isinstance(raw_group, dict):
            raise ValueError(f"第{group_index + 1}个选配组格式无效")
        name = bounded_text(
            raw_group.get("name") or raw_group.get("groupName"),
            PRODUCT_OPTIONAL_GROUP_NAME_MAX_LENGTH,
            "选配组名称",
            required=True,
        )
        name_key = name.casefold()
        if name_key in seen_group_names:
            raise ValueError(f"选配组名称重复：{name}")
        seen_group_names.add(name_key)
        selection_type = normalize_optional_selection_type(
            raw_group.get("selectionType")
            or raw_group.get("selectionMode")
            or raw_group.get("chooseType")
        )
        required = normalize_optional_required(raw_group.get("required", raw_group.get("isRequired", False)))
        raw_items = optional_group_items_value(raw_group)
        if raw_items is None:
            raise ValueError(f"选配组「{name}」缺少产品列表")
        if not isinstance(raw_items, list):
            raise ValueError(f"选配组「{name}」产品列表格式无效")
        if not raw_items:
            raise ValueError(f"选配组「{name}」至少需要添加一个产品")

        items = []
        seen_product_ids = set()
        for item_index, raw_item in enumerate(raw_items):
            product_id = product_id_text(optional_group_item_product_id(raw_item))
            if not product_id:
                raise ValueError(f"选配组「{name}」第{item_index + 1}个产品ID无效")
            if owner_id and product_id == owner_id:
                raise ValueError("选配产品不能包含当前产品")
            if product_id in seen_product_ids:
                raise ValueError(f"选配组「{name}」中产品不能重复")
            seen_product_ids.add(product_id)
            quantity = normalize_decimal_quantity(
                raw_item.get("quantity", 1) if isinstance(raw_item, dict) else 1,
                "产品数量",
            )
            items.append({
                "productId": product_id,
                "quantity": quantity,
                "sortOrder": bounded_sort_order(
                    raw_item.get("sortOrder") if isinstance(raw_item, dict) else None,
                    item_index,
                    "选配产品顺序",
                ),
            })
        total_items += len(items)
        if total_items > PRODUCT_OPTIONAL_PRODUCT_LIMIT:
            raise ValueError(f"选配产品最多设置{PRODUCT_OPTIONAL_PRODUCT_LIMIT}个")
        result.append({
            "name": name,
            "selectionType": selection_type,
            "required": required,
            "sortOrder": bounded_sort_order(
                raw_group.get("sortOrder"),
                group_index,
                "选配组顺序",
            ),
            "items": items,
        })
    return result


def optional_group_specs_from_legacy_ids(product_ids, owner_id=""):
    normalized_ids = normalize_optional_product_ids(product_ids, owner_id=owner_id)
    if not normalized_ids:
        return []
    return [{
        "name": "选配件",
        "selectionType": ProductArchiveProductOptionalGroup.SELECTION_MULTIPLE,
        "required": False,
        "sortOrder": 0,
        "items": [
            {"productId": product_id, "quantity": Decimal("1"), "sortOrder": index}
            for index, product_id in enumerate(normalized_ids)
        ],
    }]


def optional_groups_supplied(source):
    return isinstance(source, dict) and ("optionalGroups" in source or "optional_groups" in source)


def optional_groups_from_payload(source, owner_id=""):
    source = source if isinstance(source, dict) else {}
    if optional_groups_supplied(source):
        return normalize_optional_group_specs(
            source.get("optionalGroups", source.get("optional_groups")),
            owner_id=owner_id,
        )
    if "optionalProductIds" in source:
        return optional_group_specs_from_legacy_ids(source.get("optionalProductIds"), owner_id=owner_id)
    if "optionalProducts" in source:
        return optional_group_specs_from_legacy_ids(source.get("optionalProducts"), owner_id=owner_id)
    return None


def optional_product_ids_from_payload(payload, owner_id=""):
    source = payload if isinstance(payload, dict) else {}
    if optional_groups_supplied(source):
        specs = optional_groups_from_payload(source, owner_id=owner_id)
        return product_id_texts([
            option["productId"]
            for group in specs or []
            for option in group["items"]
        ])
    if "optionalProductIds" in source:
        return normalize_optional_product_ids(source.get("optionalProductIds"), owner_id=owner_id)
    if "optionalProducts" in source:
        return normalize_optional_product_ids(source.get("optionalProducts"), owner_id=owner_id)
    return []


def validate_active_product_ids(product_ids):
    raw_ids = product_id_items(product_ids)
    invalid_ids = [text(value) for value in raw_ids if text(value) and product_id_int(value) is None]
    if invalid_ids:
        raise ValueError(f"产品ID必须是正整数：{', '.join(invalid_ids[:5])}")
    ids = product_id_texts(raw_ids)
    if not ids:
        return ids
    existing_ids = set(ProductArchiveProduct.objects.filter(
        pk__in=product_id_ints(ids),
        deleted_at__isnull=True,
    ).values_list("pk", flat=True))
    existing_ids = {str(value) for value in existing_ids}
    missing_ids = [product_id for product_id in ids if product_id not in existing_ids]
    if missing_ids:
        raise ValueError(f"关联产品不存在或已删除：{', '.join(missing_ids[:5])}")
    return ids


def apply_product_optional_groups(item, source):
    """Replace a product's option groups when the request explicitly supplies them."""
    if item is None or not isinstance(source, dict):
        return False
    if not (optional_groups_supplied(source) or "optionalProductIds" in source or "optionalProducts" in source):
        return False

    specs = optional_groups_from_payload(source, owner_id=str(item.pk)) or []
    product_ids = [
        option["productId"]
        for group in specs
        for option in group["items"]
    ]

    # Keep validation, relation replacement, and the compatibility projection
    # in one transaction. This function is also used by import paths and by
    # a few maintenance callers that do not already open an outer transaction.
    with transaction.atomic():
        lock_active_products(product_ids)
        ProductArchiveProductOptionalGroup.objects.filter(product_id=item.pk).delete()
        for group in specs:
            group_record = ProductArchiveProductOptionalGroup.objects.create(
                product_id=item.pk,
                name=group["name"],
                selection_type=group["selectionType"],
                required=group["required"],
                sort_order=group["sortOrder"],
            )
            ProductArchiveProductOptionalItem.objects.bulk_create([
                ProductArchiveProductOptionalItem(
                    group=group_record,
                    option_product_id=int(option["productId"]),
                    quantity=option["quantity"],
                    sort_order=option["sortOrder"],
                )
                for option in group["items"]
            ])

        # Keep the old scalar projection for older consumers and exports. It
        # is derived from the new relation and is never the source of truth.
        payload = dict(item.payload or {})
        payload["optionalProductIds"] = product_id_ints(product_ids)
        payload.pop("optional_groups", None)
        payload.pop("optionalGroups", None)
        item.payload = payload
        item.save(update_fields=["payload", "updated_at"])
    return True


def lock_active_products(product_ids):
    ids = product_id_texts(product_ids)
    products = {
        str(product.pk): product
        for product in ProductArchiveProduct.objects.select_for_update().filter(
            pk__in=product_id_ints(ids),
        ).order_by("pk")
    }
    missing_ids = [
        product_id for product_id in ids
        if product_id not in products or products[product_id].deleted_at is not None
    ]
    if missing_ids:
        raise ValueError(f"关联产品不存在或已删除：{', '.join(missing_ids[:5])}")
    return products


def sanitize_category_tree_items(items):
    def sanitize_rows(rows, level):
        result = []
        for row in list_value(rows):
            if not isinstance(row, dict):
                continue
            name = product_category_text(row.get("name"))
            if not name:
                continue
            result_row = {**row, "name": name}
            children = sanitize_rows(row.get("children"), level + 1) if level < 4 else []
            if level < 3 or children:
                result_row["children"] = children
            else:
                result_row.pop("children", None)
            result.append(result_row)
        return result
    return sanitize_rows(items, 1)


def validate_category_tree_items(items):
    if not isinstance(items, list):
        raise ValueError("分类数据必须是数组")
    seen_ids = set()

    def validate_rows(rows, level, parent_label=""):
        if not isinstance(rows, list):
            raise ValueError(f"{parent_label or '分类'}的子分类必须是数组")
        result = []
        seen_names = set()
        level_labels = {1: "产品域", 2: "一级分类", 3: "二级分类", 4: "三级分类"}
        level_label = level_labels[level]
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                raise ValueError(f"{level_label}第{index + 1}项必须是对象")
            category_id = bounded_text(row.get("id"), 128, f"{level_label}编号", required=True)
            if category_id in seen_ids:
                raise ValueError("分类编号不能重复")
            seen_ids.add(category_id)
            raw_name = row.get("name")
            if not isinstance(raw_name, str):
                raise ValueError(f"{level_label}名称必须是文字")
            name = bounded_text(raw_name, 128, f"{level_label}名称", required=True)
            if name == DEFAULT_CATEGORY_NAME or category_id.startswith("DEFAULT-CATEGORY-"):
                raise ValueError("默认分类已取消，请使用正常分类")
            if name == REMOVED_PRODUCT_CATEGORY_NAME:
                raise ValueError(f"{level_label}不能使用保留名称“{REMOVED_PRODUCT_CATEGORY_NAME}”")
            normalized_name = name.casefold()
            if normalized_name in seen_names:
                raise ValueError(f"同级{level_label}名称不能重复")
            seen_names.add(normalized_name)
            children = row.get("children", [])
            if level == 3 and children is None:
                children = []
            if level == 4:
                if children not in (None, []):
                    raise ValueError("产品分类最多支持四级")
                result.append({**row, "id": category_id, "name": name})
                result[-1].pop("children", None)
                continue
            validated_children = validate_rows(children, level + 1, name)
            result.append({**row, "id": category_id, "name": name, "children": validated_children})
            if level == 3 and not validated_children:
                result[-1].pop("children", None)
        return result

    return validate_rows(items, 1)


def category_tree_path_entries(items):
    entries = []
    def visit(rows, parent_path=()):
        for sort_order, row in enumerate(rows):
            path = (*parent_path, product_category_text(row.get("name")))
            entries.append((text(row.get("id")), path, len(path), sort_order))
            visit(list_value(row.get("children")), path)
    visit(sanitize_category_tree_items(items))
    return entries


def validate_category_client_depth(previous_items, next_items, client_max_depth):
    if text(client_max_depth) == "4":
        return
    previous_fourth_ids = {key for key, _, level, _ in category_tree_path_entries(previous_items) if level == 4}
    next_fourth_ids = {key for key, _, level, _ in category_tree_path_entries(next_items) if level == 4}
    if previous_fourth_ids - next_fourth_ids:
        raise ProductCategoryConflictError("当前客户端未声明支持三级分类，请刷新页面后重新修改，避免丢失三级分类")


def category_tree_from_records():
    rows = list(
        ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").order_by(
            "level",
            "sort_order",
            "id",
        )
    )
    if not rows:
        return []
    children_by_parent = {}
    for row in rows:
        children_by_parent.setdefault(row.parent_id, []).append(row)

    def serialize(row):
        result = {"id": row.key, "name": row.name}
        if row.name == DEFAULT_CATEGORY_NAME:
            result["isDefault"] = True
        if row.level < 3 or (row.level == 3 and children_by_parent.get(row.pk)):
            result["children"] = [serialize(child) for child in children_by_parent.get(row.pk, [])]
        return result

    return [serialize(row) for row in children_by_parent.get(None, []) if row.level == 1]


def legacy_category_tree_items():
    tree = ProductArchiveCategoryTree.objects.filter(key="default").first()
    return sanitize_category_tree_items(tree.items if tree else [])


def ensure_relational_category_records(items=None):
    if ProductArchiveCategory.objects.exists():
        return category_tree_from_records()
    source_items = validate_category_tree_items(items if items is not None else legacy_category_tree_items())

    def create_rows(rows, level, parent=None):
        for sort_order, row in enumerate(rows):
            category = ProductArchiveCategory.objects.create(
                key=text(row.get("id")),
                parent=parent,
                name=product_category_text(row.get("name")),
                level=level,
                sort_order=sort_order,
            )
            if level < 4:
                create_rows(list_value(row.get("children")), level + 1, category)

    create_rows(source_items, 1)
    return category_tree_from_records()


def category_record_path(record):
    if record is None or not 1 <= record.level <= 4:
        return ()
    path = []
    expected_level = record.level
    while record is not None:
        if record.level != expected_level:
            return ()
        path.append(record.name)
        expected_level -= 1
        record = record.parent
    return tuple(reversed(path)) if expected_level == 0 else ()


def category_record_paths_by_id():
    return {
        row.pk: category_record_path(row)
        for row in ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent")
    }


def category_record_for_path(product_domain, level_two="", category="", level_four=""):
    values = (
        product_category_text(product_domain),
        product_category_text(level_two),
        product_category_text(category),
        product_category_text(level_four),
    )
    path = tuple(value for value in values if value)
    if values[:len(path)] != path:
        return None
    if not path:
        return None
    candidates = ProductArchiveCategory.objects.select_related("parent", "parent__parent", "parent__parent__parent").filter(
        level=len(path),
        name=path[-1],
    )
    return next((row for row in candidates if category_record_path(row) == path), None)


def product_category_path(item):
    return tuple(
        value
        for value in (
            product_category_text(item.product_domain),
            product_category_text(item.level_two),
            product_category_text(item.category),
            product_category_text(item.level_four),
        )
        if value
    )


def product_category_history_payload(item):
    # Category saves only change these business fields. Building the full
    # product projection would also load commodity/optional-product relations
    # for every locked product, including products unaffected by this save.
    return {
        "productDomain": item.product_domain,
        "levelTwo": item.level_two,
        "category": item.category,
        "levelFour": item.level_four,
    }


def backfill_product_category_nodes(products=None):
    path_to_id = {path: category_id for category_id, path in category_record_paths_by_id().items() if path}
    rows = products if products is not None else ProductArchiveProduct.objects.filter(
        category_node__isnull=True, deleted_at__isnull=True,
    )
    updated = 0
    for item in rows:
        if item.deleted_at is not None or item.category_node_id is not None:
            continue
        category_id = path_to_id.get(product_category_path(item))
        if category_id is None:
            continue
        ProductArchiveProduct.objects.filter(pk=item.pk, category_node__isnull=True).update(
            category_node_id=category_id,
        )
        item.category_node_id = category_id
        updated += 1
    return updated


def apply_category_path_to_product(item, path, category_node=None):
    values = [*path, "", "", "", ""][:4]
    product_domain, level_two, category, level_four = values
    payload = dict(item.payload or {})
    payload.pop("levelOne", None)
    payload["id"] = item.pk
    payload["productDomain"] = product_domain
    payload["levelTwo"] = level_two
    payload["category"] = category
    # Keep legacy empty caches unchanged; adding a level must not rewrite all products.
    if level_four or "levelFour" in payload:
        payload["levelFour"] = level_four
    changed = (
        item.product_domain,
        item.level_two,
        item.category,
        item.level_four,
        item.category_node_id,
    ) != (
        product_domain,
        level_two,
        category,
        level_four,
        category_node.pk if category_node is not None else item.category_node_id,
    ) or payload != (item.payload or {})
    if not changed:
        return False
    item.product_domain = product_domain
    item.level_two = level_two
    item.category = category
    item.level_four = level_four
    if category_node is not None:
        item.category_node = category_node
    item.payload = payload
    item.save(update_fields=[
        "product_domain",
        "level_two",
        "category",
        "level_four",
        "category_node",
        "payload",
        "updated_at",
    ])
    return True


def synchronize_product_category_caches(products=None):
    paths_by_id = category_record_paths_by_id()
    rows = products if products is not None else ProductArchiveProduct.objects.filter(category_node__isnull=False)
    updated = []
    for item in rows:
        path = paths_by_id.get(item.category_node_id)
        if path and apply_category_path_to_product(item, path):
            updated.append(item)
    return updated


def category_has_introduction_media(category):
    media = category.introduction_media or {}
    return bool(media.get("video") or media.get("videos") or media.get("files"))


def synchronize_category_records(next_items, *, move_to_defaults=False, locked_products=None, reassigned_products=None):
    next_items = validate_category_tree_items(next_items)
    previous_items = category_tree_from_records()
    if move_to_defaults:
        raise ProductCategoryConflictError("分类删除规则已更新，请刷新后重试")
    previous_key_by_path = {path: key for key, path, _, _ in category_tree_path_entries(previous_items)}
    for key, path, _, _ in category_tree_path_entries(next_items):
        previous_key = previous_key_by_path.get(path)
        if previous_key and previous_key != key:
            raise ProductCategoryConflictError("分类编号发生变化，请刷新页面后重新修改")

    existing_rows = list(ProductArchiveCategory.objects.select_for_update().order_by("level", "id"))
    existing_by_key = {row.key: row for row in existing_rows}
    next_keys = set()

    def save_rows(rows, level, parent=None):
        for sort_order, row in enumerate(rows):
            key = text(row.get("id"))
            next_keys.add(key)
            category = existing_by_key.get(key)
            if category is None:
                category = ProductArchiveCategory.objects.create(
                    key=key,
                    parent=parent,
                    name=product_category_text(row.get("name")),
                    level=level,
                    sort_order=sort_order,
                )
                existing_by_key[key] = category
            else:
                next_values = (parent.pk if parent else None, product_category_text(row.get("name")), level, sort_order)
                if (category.parent_id, category.name, category.level, category.sort_order) != next_values:
                    category.parent = parent
                    category.name = next_values[1]
                    category.level = level
                    category.sort_order = sort_order
                    category.save(update_fields=["parent", "name", "level", "sort_order", "updated_at"])
            if level < 4:
                save_rows(list_value(row.get("children")), level + 1, category)

    save_rows(next_items, 1)
    removed_rows = [row for row in existing_rows if row.key not in next_keys]
    if removed_rows:
        removed_ids = [row.pk for row in removed_rows]
        occupied_media = [row.name for row in removed_rows if category_has_introduction_media(row)]
        if occupied_media:
            raise ProductCategoryConflictError(f"分类仍有介绍资料，不能删除：{'、'.join(occupied_media[:5])}。请先移走介绍资料")
        previous_paths = {key: path for key, path, _, _ in category_tree_path_entries(previous_items)}
        path_to_id = {previous_paths[row.key]: row.pk for row in removed_rows}
        products = locked_products if locked_products is not None else ProductArchiveProduct.objects.only(
            "category_node_id", "product_domain", "level_two", "category", "level_four",
        )
        count_by_id = {}
        for product in products:
            category_id = product.category_node_id
            # Older recycled products may deliberately have no category FK.
            # A missing historical descendant still occupies its surviving
            # ancestors, matching the deletion preview's prefix check.
            if category_id is None:
                product_path = product_category_path(product)
                category_id = next((
                    path_to_id[product_path[:depth]]
                    for depth in range(len(product_path), 0, -1)
                    if product_path[:depth] in path_to_id
                ), None)
            if category_id in removed_ids:
                count_by_id[category_id] = count_by_id.get(category_id, 0) + 1
        if count_by_id:
            examples = [
                f"{row.name}（{count_by_id[row.pk]}个产品）"
                for row in removed_rows
                if row.pk in count_by_id
            ]
            raise ProductCategoryConflictError(
                f"分类仍有关联产品，不能直接删除：{'、'.join(examples[:5])}。请先调整产品分类"
            )
        for row in sorted(removed_rows, key=lambda item: (item.level, item.pk), reverse=True):
            row.delete()

    saved_items = category_tree_from_records()
    ProductArchiveCategoryTree.objects.update_or_create(
        key="default",
        defaults={"items": saved_items},
    )
    return saved_items


def validate_product_category_path(payload, category_items, *, require_domain=True):
    source = payload or {}
    values = (
        bounded_text(product_domain_from_payload(source), 128, "产品域"),
        bounded_text(product_category_text(source.get("levelTwo")), 128, "一级分类"),
        bounded_text(product_category_text(source.get("category")), 128, "二级分类"),
        bounded_text(product_category_text(source.get("levelFour")), 128, "三级分类"),
    )
    labels = ("产品域", "一级分类", "二级分类", "三级分类")
    if require_domain and not values[0]:
        raise ValueError("请选择有效的产品域")
    rows = category_items
    for index, value in enumerate(values):
        if not value:
            if any(values[index + 1:]):
                raise ValueError(f"选择下级分类前必须先选择{labels[index]}")
            break
        node = next((row for row in list_value(rows) if product_category_text(row.get("name")) == value), None)
        if node is None:
            raise ValueError(f"{labels[index]}不存在，请刷新后重试")
        rows = node.get("children")
    return values


def resolve_product_restore_category(request, item, payload):
    supplied = "categoryPath" in payload
    path_payload = payload.get("categoryPath") if supplied else product_category_history_payload(item)
    if supplied:
        if not isinstance(path_payload, dict):
            return None, bad_request("恢复分类必须是对象")
        if product_domain_from_payload(path_payload) != product_category_text(item.product_domain):
            return None, bad_request("恢复时不能更改产品域，请在原产品域内选择分类")
        permissions = effective_product_field_permissions(request, item.product_domain)
        if not field_permission_is_editable(permissions, "categoryInfo"):
            return None, bad_request("当前无分类编辑权限，请联系有权限的人员选择分类后恢复", status=403)
    try:
        category_items = current_category_tree_items()
        values = validate_product_category_path(path_payload, category_items, require_domain=True)
        ensure_relational_category_records(category_items)
        category_node = category_record_for_path(*values)
        if category_node is None:
            raise ValueError("分类不存在，请刷新后重试")
    except ValueError as exc:
        if supplied:
            return None, bad_request(str(exc))
        message = "原分类已删除，请在原产品域内选择当前有效分类后恢复"
        return None, json_response({
            "ok": False, "code": "PRODUCT_RESTORE_CATEGORY_REQUIRED",
            "error": message, "message": message,
        }, status=409)
    return category_node, None


def validate_certificate_required_payload(payload):
    bounded_text(payload.get("name"), 255, "材料名称", required=True)
    if not normalize_certificate_type(payload.get("type")):
        raise ValueError("证书类型必填")
    raw_preview_url = text(payload.get("previewUrl"))
    if raw_preview_url.lower().startswith("data:") and not raw_preview_url.lower().startswith((
        "data:image/png;base64,",
        "data:image/jpeg;base64,",
        "data:image/gif;base64,",
        "data:image/webp;base64,",
        "data:image/bmp;base64,",
        "data:application/pdf;base64,",
    )):
        raise ValueError("证书附件仅支持图片、PDF")
    preview_url = normalize_resource_url(
        raw_preview_url,
        allow_image_data=True,
        allow_pdf_data=True,
    )
    if not preview_url:
        raise ValueError("材料附件必填")
    if not certificate_attachment_kind(preview_url, payload.get("previewFileName"), payload.get("previewFileType")):
        raise ValueError("证书附件仅支持图片、PDF")


def validate_parameter_required_payload(payload):
    missing = [
        label
        for key, label in (("bid", "投标参数"), ("tender", "招标参数"))
        if not text((payload or {}).get(key))
    ]
    if missing:
        raise ValueError("、".join(missing) + "都需要填写")


def normalize_certificate_product_ids(payload):
    product_ids = product_id_texts(payload.get("productIds"))
    owner_id = product_id_text(payload.get("ownerProductId"))
    if owner_id and owner_id not in product_ids:
        product_ids.insert(0, owner_id)
    return validate_active_product_ids(product_ids)


def certificate_attachment_kind(preview_url, file_name="", file_type=""):
    try:
        preview_url = normalize_resource_url(
            preview_url,
            allow_image_data=True,
            allow_pdf_data=True,
        ).lower()
    except ValueError:
        return ""
    file_name = text(file_name).lower()
    file_type = text(file_type).lower()
    if not preview_url:
        return ""
    if (
        file_type.startswith("image/")
        or preview_url.startswith("data:image/")
        or file_name.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"))
        or urlsplit(preview_url).path.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"))
    ):
        return "image"
    if (
        file_type == "application/pdf"
        or preview_url.startswith("data:application/pdf")
        or file_name.endswith(".pdf")
        or urlsplit(preview_url).path.lower().endswith(".pdf")
    ):
        return "pdf"
    return ""


def payload_with_id(payload, code):
    data = dict(payload or {})
    data["id"] = code
    return data


def deleted_at_text(item):
    return item.deleted_at.isoformat() if getattr(item, "deleted_at", None) else ""


def archive_queryset(model, request):
    queryset = model.objects.all()
    if truthy_query_param(request.GET.get("onlyDeleted")):
        queryset = queryset.filter(deleted_at__isnull=False)
        return filter_product_queryset_by_managed_domains(queryset, request) if model is ProductArchiveProduct else queryset
    if truthy_query_param(request.GET.get("includeDeleted")):
        return filter_product_queryset_by_managed_domains(queryset, request) if model is ProductArchiveProduct else queryset
    queryset = queryset.filter(deleted_at__isnull=True)
    return filter_product_queryset_by_managed_domains(queryset, request) if model is ProductArchiveProduct else queryset


def product_field_permissions_for_item(request, item, fallback=None, cache=None):
    if request is None:
        return fallback
    product_domain = product_category_text(getattr(item, "product_domain", ""))
    if cache is not None:
        if product_domain not in cache:
            cache[product_domain] = effective_product_field_permissions(request, product_domain)
        return cache[product_domain]
    return effective_product_field_permissions(request, product_domain)


def product_image_variant_url(item, slot, variant="thumbnail"):
    normalized_slot = normalize_product_image_slot(slot)
    normalized_variant = normalize_product_image_variant(variant)
    if not normalized_slot or not normalized_variant or not product_image_slot_url(item, normalized_slot):
        return ""
    product_id = quote(str(getattr(item, "pk", "")), safe="")
    if not product_id:
        return ""
    return (
        f"/api/product-archive/products/{product_id}/image/"
        f"?slot={quote(normalized_slot, safe='')}&variant={quote(normalized_variant, safe='')}"
    )


def product_image_field_key(slot):
    return "sizeImage" if normalize_product_image_slot(slot) == "size" else "imageData"


def product_image_field_label(slot):
    return "尺寸图" if product_image_field_key(slot) == "sizeImage" else "产品图片"


def product_gallery_variant_payload(item):
    detail_slots = [f"detail-{index}" for index in range(1, PRODUCT_DETAIL_IMAGE_SLOT_COUNT + 1)]
    payload = item.payload if isinstance(getattr(item, "payload", None), dict) else {}
    other_images = payload.get("otherImages") if isinstance(payload.get("otherImages"), list) else []
    other_slots = [f"other-{index}" for index in range(1, len(other_images) + 1)]
    return {
        "imageThumb": product_image_variant_url(item, "cover", "thumbnail"),
        "imagePreview": product_image_variant_url(item, "cover", "preview"),
        "sizeImageThumb": product_image_variant_url(item, "size", "thumbnail"),
        "sizeImagePreview": product_image_variant_url(item, "size", "preview"),
        "detailImageThumbs": [
            product_image_variant_url(item, slot, "thumbnail") for slot in detail_slots
        ],
        "detailImagePreviews": [
            product_image_variant_url(item, slot, "preview") for slot in detail_slots
        ],
        "otherImageThumbs": [
            product_image_variant_url(item, slot, "thumbnail") for slot in other_slots
        ],
        "otherImagePreviews": [
            product_image_variant_url(item, slot, "preview") for slot in other_slots
        ],
    }


def optional_product_ids_for_item(item, *, use_relations=True):
    """Return option product IDs without trusting client-side display rows."""
    if item is None:
        return []
    if use_relations:
        relation_queryset = ProductArchiveProductOptionalItem.objects.filter(
            group__product_id=item.pk,
        ).order_by("group__sort_order", "group_id", "sort_order", "id")
        relation_ids = product_id_texts(relation_queryset.values_list("option_product_id", flat=True))
        if ProductArchiveProductOptionalGroup.objects.filter(product_id=item.pk).exists():
            return relation_ids
    payload = item.payload if isinstance(getattr(item, "payload", None), dict) else {}
    try:
        return optional_product_ids_from_payload(
            payload,
            owner_id=str(getattr(item, "pk", "") or ""),
        )
    except (TypeError, ValueError):
        # A malformed legacy payload should not make an otherwise readable
        # product detail fail. Save paths still validate strictly.
        return []


def optional_group_item_field(item, field_name, default=None):
    """Read a grouped option field from either a model row or legacy dict."""
    if isinstance(item, dict):
        return item.get(field_name, default)
    return getattr(item, field_name, default)


def _optional_product_display_row(related, request=None, permission_cache=None):
    if related is None:
        return None
    permissions = product_field_permissions_for_item(
        request,
        related,
        cache=permission_cache,
    ) if request is not None else None
    row = product_directory_to_dict(related, field_permissions=permissions)
    if permissions is None or field_permission_is_visible(permissions, "imageData"):
        related_payload = related.payload if isinstance(getattr(related, "payload", None), dict) else {}
        row["imageTone"] = related_payload.get("imageTone") or "#dbeafe"
        row["imageThumb"] = product_image_variant_url(related, "cover", "thumbnail")
    return row


def optional_group_payloads_for_items(items, request=None):
    """Serialize grouped options for many products with a bounded query count."""
    product_rows = [item for item in list(items or []) if item is not None]
    if not product_rows:
        return {}
    product_ids = [item.pk for item in product_rows]
    groups_by_product = {product_id: [] for product_id in product_ids}
    groups = list(ProductArchiveProductOptionalGroup.objects.filter(
        product_id__in=product_ids,
    ).order_by("product_id", "sort_order", "id"))
    for group in groups:
        groups_by_product[group.product_id].append(group)
    group_product_ids = {group.pk: group.product_id for group in groups}

    rows_by_product_group = {}
    related_by_id = {}
    option_rows = list(ProductArchiveProductOptionalItem.objects.filter(
        group_id__in=[group.pk for group in groups],
    ).select_related("option_product").order_by(
        "group_id", "sort_order", "id",
    ))
    for option_row in option_rows:
        rows_by_product_group.setdefault(
            (group_product_ids[option_row.group_id], option_row.group_id),
            [],
        ).append(option_row)
        related_by_id[option_row.option_product_id] = option_row.option_product

    for item in product_rows:
        if groups_by_product[item.pk]:
            continue
        # Keep products created by older clients readable until their next save.
        legacy_ids = optional_product_ids_for_item(item, use_relations=False)
        if not legacy_ids:
            continue
        legacy_payload = item.payload if isinstance(getattr(item, "payload", None), dict) else {}
        legacy_source = legacy_payload.get("optionalProductIds")
        if not isinstance(legacy_source, list):
            legacy_source = legacy_payload.get("optionalProducts")
        legacy_quantities = {}
        for raw_option in legacy_source if isinstance(legacy_source, list) else []:
            option_id = product_id_text(optional_group_item_product_id(raw_option))
            if not option_id or option_id in legacy_quantities:
                continue
            raw_quantity = raw_option.get("quantity", 1) if isinstance(raw_option, dict) else 1
            try:
                legacy_quantities[option_id] = normalize_decimal_quantity(raw_quantity, "产品数量")
            except ValueError:
                legacy_quantities[option_id] = Decimal("1")
        groups_by_product[item.pk] = [None]
        rows_by_product_group[(item.pk, None)] = [
            {
                "option_product_id": int(product_id),
                "quantity": legacy_quantities.get(product_id, Decimal("1")),
                "sort_order": index,
                "pk": None,
            }
            for index, product_id in enumerate(legacy_ids)
        ]

    unresolved_ids = {
        int(optional_group_item_field(row, "option_product_id"))
        for rows in rows_by_product_group.values()
        for row in rows
        if int(optional_group_item_field(row, "option_product_id")) not in related_by_id
    }
    if unresolved_ids:
        related_by_id.update({
            related.pk: related
            for related in ProductArchiveProduct.objects.filter(pk__in=unresolved_ids)
        })

    managed_domains = effective_product_managed_domain_names(request) if request is not None else None
    managed_domain_names = set(managed_domains or [])
    permission_cache = {} if request is not None else None
    result = {}
    for item in product_rows:
        serialized_groups = []
        item_groups = groups_by_product[item.pk]
        for group_index, group in enumerate(item_groups):
            group_rows = []
            group_id = group.pk if group is not None else None
            for option_row in rows_by_product_group.get((item.pk, group_id), []):
                option_product_id = int(optional_group_item_field(option_row, "option_product_id"))
                related = related_by_id.get(option_product_id)
                if related is None:
                    continue
                if (
                    managed_domains is not None
                    and product_category_text(related.product_domain) not in managed_domain_names
                ):
                    continue
                display_row = _optional_product_display_row(related, request, permission_cache)
                if display_row is None:
                    continue
                group_rows.append({
                    **display_row,
                    "itemId": int(optional_group_item_field(option_row, "pk")) if optional_group_item_field(option_row, "pk") else None,
                    "productId": int(related.pk),
                    "id": int(related.pk),
                    "quantity": decimal_quantity_to_text(optional_group_item_field(option_row, "quantity")),
                    "sortOrder": int(optional_group_item_field(option_row, "sort_order", 0) or 0),
                })
            if group is None:
                group_payload = {
                    "id": None,
                    "name": "选配件",
                    "selectionType": ProductArchiveProductOptionalGroup.SELECTION_MULTIPLE,
                    "required": False,
                    "sortOrder": 0,
                }
            else:
                group_payload = {
                    "id": int(group.pk),
                    "name": group.name,
                    "selectionType": group.selection_type,
                    "required": bool(group.required),
                    "sortOrder": int(group.sort_order or group_index),
                }
            group_payload["items"] = group_rows
            serialized_groups.append(group_payload)
        result[item.pk] = serialized_groups
    return result


def optional_group_payloads_for_item(item, request=None):
    if item is None:
        return []
    return optional_group_payloads_for_items([item], request=request).get(item.pk, [])


def optional_product_rows_for_item(item, request=None):
    rows = []
    for group in optional_group_payloads_for_item(item, request=request):
        for option in group.get("items", []):
            rows.append({
                **option,
                "groupId": group.get("id"),
                "groupName": group.get("name", ""),
                "selectionType": group.get("selectionType"),
                "required": bool(group.get("required")),
            })
    return rows


def product_to_dict(
    item,
    field_permissions=None,
    *,
    include_optional_products=False,
    request=None,
    commodity_payload=_PRODUCT_RELATION_PAYLOAD_UNSET,
    optional_groups=_PRODUCT_RELATION_PAYLOAD_UNSET,
):
    # Product identity is deliberately rebuilt from model columns. Never let
    # an old payload alias become a second source of truth.
    data = strip_product_identity_payload(
        refresh_local_file_urls(dict(item.payload or {}))
    )
    for field_key in PRODUCT_MATERIAL_FIELDS:
        data.setdefault(field_key, [])
    if isinstance(data.get("priceInfo"), dict):
        data["priceInfo"] = with_calculated_product_auto_prices(data["priceInfo"], product_domain=item.product_domain)
    data.pop(PRODUCT_DELETE_LINK_SNAPSHOT_KEY, None)
    data.pop("levelOne", None)
    data.pop("owner", None)
    data.update(product_gallery_variant_payload(item))
    data.update({
        "id": item.pk,
        "kingdeeCode": product_kingdee_code(item),
        "name": item.name,
        "shortName": item.short_name,
        "model": item.model,
        "brand": item.brand,
        "unit": item.unit,
        "productDomain": item.product_domain,
        "levelTwo": item.level_two,
        "category": item.category,
        "levelFour": item.level_four,
        "status": item.status,
        "lifecycle": item.lifecycle,
        "productAttribute": normalize_product_attribute(
            getattr(item, "product_attribute", ""),
            strict=False,
        ),
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
        "revision": item_revision(item),
    })
    if field_permissions is None or field_permission_is_visible(field_permissions, "commodityInfo"):
        if commodity_payload is _PRODUCT_RELATION_PAYLOAD_UNSET:
            commodity_payload = product_commodity_payload(item)
        data.update(commodity_payload)
    optional_visible = field_permissions is None or field_permission_is_visible(field_permissions, "optionalProducts")
    if optional_visible and optional_groups is _PRODUCT_RELATION_PAYLOAD_UNSET:
        optional_groups = optional_group_payloads_for_item(item, request=request)
    elif not optional_visible:
        optional_groups = []
    optional_ids = [
        option["productId"]
        for group in optional_groups
        for option in group.get("items", [])
        if option.get("productId")
    ] if optional_visible else []
    data["optionalProductIds"] = product_id_ints(optional_ids)
    # Product measurements live in the JSON payload for compatibility with
    # the existing product archive schema. Always expose a stable shape and
    # recompute the derived volume instead of trusting a client-supplied value.
    data["packageSize"] = normalize_product_package_size(data.get("packageSize"), strict=False)
    data["productSize"] = normalize_product_size(data.get("productSize"), strict=False)
    data["grossWeight"] = normalize_product_gross_weight(data.get("grossWeight"), strict=False)
    data["netWeight"] = normalize_product_net_weight(data.get("netWeight"), strict=False)
    data["sizeImage"] = text(data.get("sizeImage"))
    data = normalize_product_other_info(data, strict=False)
    result = preserve_product_identity_payload_keys(
        apply_product_field_permissions_to_payload(data, field_permissions),
        item,
        field_permissions,
    )
    if include_optional_products and optional_visible:
        result["optionalGroups"] = optional_groups
        result["optionalProducts"] = [
            {
                **option,
                "groupId": group.get("id"),
                "groupName": group.get("name", ""),
                "selectionType": group.get("selectionType"),
                "required": bool(group.get("required")),
            }
            for group in optional_groups
            for option in group.get("items", [])
        ]
    return result


def product_detail_to_dict(item, field_permissions=None, request=None, *, include_bom=True):
    data = product_to_dict(
        item,
        field_permissions=field_permissions,
        include_optional_products=True,
        request=request,
    )
    # Some older payloads carry an embedded BOM snapshot. Only the live
    # sources below should populate BOM fields on a detail response.
    data.pop("bomRows", None)
    data.pop("bomCombinationRows", None)
    if field_permissions is None or field_permission_is_visible(field_permissions, "parameterInfo"):
        with product_parameter_detail_scope(item) as include_legacy_bindings:
            product_parameters = ordered_product_parameter_rows(item)
            source_parameter_codes = unique_text_list([
                text(parameter.source_parameter_id or (parameter.payload or {}).get("sourceParameterId"))
                for parameter in product_parameters
            ])
            source_parameters = ProductArchiveParameter.objects.filter(
                code__in=source_parameter_codes,
                deleted_at__isnull=True,
            )
            data["parameterRows"] = [
                *parameters_to_dicts(source_parameters, include_legacy_bindings=include_legacy_bindings),
                *[product_parameter_to_dict(parameter) for parameter in product_parameters],
            ]
    if include_bom and (request is None or request_can_view_bom(request)):
        from . import bom_split
        if bom_split.external(request):
            transferred = bom_split.browser_product_bom(request, item.pk) if request is not None else bom_split.internal_boms([item.pk]).get(item.pk, {})
            data["bomRows"] = transferred.get("bomRows", [])
            data["bomCombinationRows"] = transferred.get("bomCombinationRows", [])
        else:
            data["bomRows"] = product_bom_material_rows_to_dicts(item)
            data["bomCombinationRows"] = product_bom_combination_rows_to_dicts(item, request=request)
    return data


def normalize_product_parameter_preview_rows(rows):
    result = []
    for index, row in enumerate(list_value(rows)[:PRODUCT_PARAMETER_PREVIEW_LIMIT]):
        if not isinstance(row, dict):
            continue
        scope = text(row.get("scope") or row.get("parameterScope"))
        source_parameter_id = text(row.get("sourceParameterId") or row.get("sourceParameterCode"))
        if source_parameter_id:
            scope = "shared"
        elif scope in {"shared", "共有参数"}:
            scope = "shared"
        elif scope in {"unique", "独有参数"}:
            scope = "unique"
        else:
            scope = "unique"
        tags = normalize_tags(row.get("tags") or row.get("tag"))
        result.append({
            "id": text(row.get("id")) or f"parameter-preview-{index + 1}",
            "number": index + 1,
            "shared": scope == "shared",
            "scope": scope,
            "parameterScope": scope,
            "sourceParameterId": source_parameter_id,
            "tag": tags[0] if tags else text(row.get("tag")),
            "tags": tags,
            "scheme": text(row.get("scheme")),
            "tender": text(row.get("tender")),
            "bid": text(row.get("bid")),
            "note": text(row.get("note")),
        })
    return result


def product_parameter_preview_row_to_dict(parameter, number):
    payload = parameter.payload if isinstance(parameter.payload, dict) else {}
    source_parameter_code = text(parameter.source_parameter_id or payload.get("sourceParameterId"))
    scope = text(payload.get("scope") or payload.get("parameterScope"))
    if source_parameter_code:
        scope = "shared"
    elif scope in {"shared", "共有参数"}:
        scope = "shared"
    elif scope in {"unique", "独有参数"}:
        scope = "unique"
    else:
        scope = "unique"
    tags = normalize_tags(payload.get("tags") or parameter.tag)
    return {
        "id": parameter.code,
        "number": number,
        "shared": scope == "shared",
        "scope": scope,
        "parameterScope": scope,
        "sourceParameterId": source_parameter_code,
        "tag": tags[0] if tags else text(parameter.tag),
        "tags": tags,
        "scheme": text(parameter.scheme),
        "tender": text(parameter.tender),
        "bid": text(parameter.bid),
        "note": text(parameter.note),
    }


def ordered_product_parameter_rows(product):
    if product is None:
        return []
    rows = list(ProductArchiveProductParameter.objects.filter(
        deleted_at__isnull=True,
        product_id=product.pk,
    ).order_by("id"))
    payload = product.payload if isinstance(product.payload, dict) else {}
    order = [item for item in unique_text_list(payload.get("parameterOrder")) if item]
    if not order:
        return rows
    order_index = {code: index for index, code in enumerate(order)}
    original_index = {row.code: index for index, row in enumerate(rows)}
    return sorted(rows, key=lambda row: (order_index.get(row.code, 10 ** 9), original_index.get(row.code, 10 ** 9)))


def build_product_parameter_preview_rows_from_rows(product, rows):
    if product is None:
        return []
    parameter_rows = list(rows or [])
    payload = product.payload if isinstance(product.payload, dict) else {}
    order = [item for item in unique_text_list(payload.get("parameterOrder")) if item]
    if order:
        order_index = {code: index for index, code in enumerate(order)}
        original_index = {row.code: index for index, row in enumerate(parameter_rows)}
        parameter_rows = sorted(
            parameter_rows,
            key=lambda row: (order_index.get(row.code, 10 ** 9), original_index.get(row.code, 10 ** 9)),
        )
    return [
        product_parameter_preview_row_to_dict(parameter, index + 1)
        for index, parameter in enumerate(parameter_rows[:PRODUCT_PARAMETER_PREVIEW_LIMIT])
    ]


def build_product_parameter_preview_rows(product):
    return build_product_parameter_preview_rows_from_rows(product, ordered_product_parameter_rows(product))


def refresh_product_parameter_preview(product):
    if product is None:
        return None
    payload = dict(product.payload or {})
    next_rows = build_product_parameter_preview_rows(product)
    if normalize_product_parameter_preview_rows(payload.get(PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY)) == next_rows:
        return product
    payload[PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY] = next_rows
    product.payload = payload
    product.save(update_fields=["payload", "updated_at"])
    return product


def refresh_product_parameter_previews_for_product_ids(product_ids):
    ids = product_id_texts(product_ids)
    if not ids:
        return []
    products_by_id = {
        str(product.pk): product
        for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(ids))
    }
    result = []
    for product_id in ids:
        product = products_by_id.get(product_id)
        if product is None:
            continue
        result.append(refresh_product_parameter_preview(product))
    return [product for product in result if product is not None]


def product_directory_to_dict(item, field_permissions=None, commodity_summary=None):
    payload = item.payload if isinstance(item.payload, dict) else {}
    kingdee_code = product_kingdee_code(item, payload)
    data = {
        "id": item.pk,
        "kingdeeCode": kingdee_code,
        "name": item.name,
        "shortName": item.short_name,
        "model": item.model,
        "brand": item.brand,
        "unit": item.unit,
        "productDomain": item.product_domain,
        "levelTwo": item.level_two,
        "category": item.category,
        "levelFour": item.level_four,
        "status": item.status,
        "lifecycle": item.lifecycle,
        "productAttribute": normalize_product_attribute(
            getattr(item, "product_attribute", ""),
            strict=False,
        ),
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
    }
    if field_permissions is None or field_permission_is_visible(field_permissions, "commodityInfo"):
        data["commodity"] = commodity_summary
    return preserve_product_identity_payload_keys(
        apply_product_field_permissions_to_payload(data, field_permissions),
        item,
        field_permissions,
    )


def product_directory_to_dicts(rows, field_permissions=None, request=None):
    product_rows = list(rows)
    permission_cache = {} if request is not None else None
    permissions_by_row = [
        product_field_permissions_for_item(request, item, field_permissions, permission_cache)
        for item in product_rows
    ]
    commodity_rows = [
        item
        for item, permissions in zip(product_rows, permissions_by_row)
        if permissions is None or field_permission_is_visible(permissions, "commodityInfo")
    ]
    commodity_summaries = commodity_summary_map(commodity_rows)
    return [
        product_directory_to_dict(
            item,
            field_permissions=permissions,
            commodity_summary=commodity_summaries.get(item.pk),
        )
        for item, permissions in zip(product_rows, permissions_by_row)
    ]


def product_list_to_dict(
    item,
    field_permissions=None,
    parameter_preview_rows=_PRODUCT_LIST_PARAMETER_PREVIEW_UNSET,
    embed_thumbnail=False,
    commodity_summary=None,
    bom_price_change=None,
    optional_groups=_PRODUCT_RELATION_PAYLOAD_UNSET,
):
    payload = item.payload if isinstance(item.payload, dict) else {}
    raw_price_info = payload.get("priceInfo") if isinstance(payload.get("priceInfo"), dict) else {}
    price_info = with_calculated_product_auto_prices(raw_price_info, product_domain=item.product_domain)
    document_urls = payload.get("documentUrls") if isinstance(payload.get("documentUrls"), dict) else {}
    other_info = normalize_product_other_info(payload, strict=False)
    raw_introduction_video = payload.get("introductionVideo")
    introduction_video_summary = ({
        "fileName": text(raw_introduction_video.get("fileName")),
        "fileType": text(raw_introduction_video.get("fileType")),
        "size": raw_introduction_video.get("size") or 0,
    } if isinstance(raw_introduction_video, dict) and text(raw_introduction_video.get("url")) else {})
    kingdee_code = product_kingdee_code(item, payload)
    # The list projection only needs IDs. Use the denormalized compatibility
    # value here so a page of products does not issue one relation query per
    # row; detail responses resolve the grouped relation from the tables.
    try:
        optional_product_ids = optional_product_ids_from_payload(
            payload,
            owner_id=str(getattr(item, "pk", "") or ""),
        )
    except (TypeError, ValueError):
        optional_product_ids = []
    stored_parameter_preview_rows = normalize_product_parameter_preview_rows(payload.get(PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY))
    if stored_parameter_preview_rows:
        parameter_preview_rows = stored_parameter_preview_rows
    elif parameter_preview_rows is _PRODUCT_LIST_PARAMETER_PREVIEW_UNSET:
        parameter_preview_rows = build_product_parameter_preview_rows(item)
    else:
        parameter_preview_rows = normalize_product_parameter_preview_rows(parameter_preview_rows)
    image_visible = field_permissions is None or field_permission_is_visible(field_permissions, "imageData")
    # List responses carry only a protected, bounded thumbnail URL. The image
    # endpoint renders it on demand, so a large page never embeds image bytes.
    image_thumb = product_image_variant_url(item, "cover", "thumbnail") if image_visible else ""
    size_image_visible = field_permissions is None or field_permission_is_visible(field_permissions, "sizeImage")
    size_image_thumb = product_image_variant_url(item, "size", "thumbnail") if size_image_visible else ""
    # List rows never expose an original image URL. A missing local cache is
    # resolved by the protected thumbnail endpoint instead of downloading the source.
    image_data = ""
    data = {
        "id": item.pk,
        "kingdeeCode": kingdee_code,
        "name": item.name,
        "shortName": item.short_name,
        "model": item.model,
        "brand": item.brand,
        "unit": item.unit,
        "productDomain": item.product_domain,
        "levelTwo": item.level_two,
        "category": item.category,
        "levelFour": item.level_four,
        "status": item.status,
        "lifecycle": item.lifecycle,
        "productAttribute": normalize_product_attribute(
            getattr(item, "product_attribute", ""),
            strict=False,
        ),
        "imageTone": payload.get("imageTone") or "#dbeafe",
        "imageData": image_data,
        "imageThumb": image_thumb,
        "sizeImageThumb": size_image_thumb,
        "configInfo": text(payload.get("configInfo")),
        "packageInfo": text(payload.get("packageInfo")),
        "packageSize": normalize_product_package_size(payload.get("packageSize"), strict=False),
        "productSize": normalize_product_size(payload.get("productSize"), strict=False),
        "grossWeight": normalize_product_gross_weight(payload.get("grossWeight"), strict=False),
        "netWeight": normalize_product_net_weight(payload.get("netWeight"), strict=False),
        "hasDebuggingFee": other_info.get("hasDebuggingFee", False),
        "debuggingFee": other_info.get("debuggingFee", ""),
        "hasInstallationFee": other_info.get("hasInstallationFee", False),
        "installationFee": other_info.get("installationFee", ""),
        "introductionVideoSummary": introduction_video_summary,
        **{f"{key}Summary": [{"fileName": text(entry.get("fileName")), "size": entry.get("size", 0)}
                 for entry in list_value(payload.get(key)) if isinstance(entry, dict) and entry.get("url")]
           for key in PRODUCT_MATERIAL_FIELDS},
        "priceInfo": {key: price_info.get(key, "") for key in PRODUCT_LIST_PRICE_INFO_KEYS},
        "documentUrls": refresh_local_file_urls({
            key: document_urls.get(key, "")
            for key in PRODUCT_LIST_DOCUMENT_URL_KEYS
        }),
        "parameterOrder": list_value(payload.get("parameterOrder")),
        "parameterPreviewRows": parameter_preview_rows,
        "optionalProductIds": product_id_ints(optional_product_ids),
        "customFields": payload.get("customFields") if isinstance(payload.get("customFields"), dict) else {},
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
        "revision": item_revision(item),
    }
    if field_permissions is None or field_permission_is_visible(field_permissions, "commodityInfo"):
        data["commodity"] = commodity_summary
    result = preserve_product_identity_payload_keys(
        apply_product_field_permissions_to_payload(data, field_permissions),
        item,
        field_permissions,
    )
    if (
        optional_groups is not _PRODUCT_RELATION_PAYLOAD_UNSET
        and (field_permissions is None or field_permission_is_visible(field_permissions, "optionalProducts"))
    ):
        result["optionalGroups"] = optional_groups
    if (
        bom_price_change is not None
        and (field_permissions is None or field_permission_is_visible(field_permissions, "priceInfo.bomPrice"))
    ):
        result["bomPriceChange"] = bom_price_change
    return result


def products_to_dict(rows, field_permissions=None, request=None, ensure_thumbnails=True):
    product_rows = list(rows)
    permission_cache = {} if request is not None else None
    permissions_by_row = [
        product_field_permissions_for_item(request, item, field_permissions, permission_cache)
        for item in product_rows
    ]
    commodity_rows = [
        item
        for item, permissions in zip(product_rows, permissions_by_row)
        if permissions is None or field_permission_is_visible(permissions, "commodityInfo")
    ]
    optional_rows = [
        item
        for item, permissions in zip(product_rows, permissions_by_row)
        if permissions is None or field_permission_is_visible(permissions, "optionalProducts")
    ]
    commodity_payloads = product_commodity_payload_map(commodity_rows)
    optional_group_payloads = optional_group_payloads_for_items(optional_rows, request=request)
    return [
        product_to_dict(
            item,
            field_permissions=permissions,
            commodity_payload=commodity_payloads.get(item.pk, {}),
            optional_groups=optional_group_payloads.get(item.pk, []),
        )
        for item, permissions in zip(product_rows, permissions_by_row)
    ]


def product_list_parameter_preview_map(product_rows):
    missing_products = {
        str(product.pk): product
        for product in product_rows
        if product is not None
        and not normalize_product_parameter_preview_rows(
            (product.payload if isinstance(product.payload, dict) else {}).get(PRODUCT_PARAMETER_PREVIEW_PAYLOAD_KEY)
        )
    }
    if not missing_products:
        return {}
    grouped_rows = {product_id: [] for product_id in missing_products}
    for row in ProductArchiveProductParameter.objects.filter(
        deleted_at__isnull=True,
        product_id__in=product_id_ints(missing_products),
    ).order_by("id"):
        if str(row.product_id) in grouped_rows:
            grouped_rows[str(row.product_id)].append(row)
    return {
        product_id: build_product_parameter_preview_rows_from_rows(product, grouped_rows.get(product_id, []))
        for product_id, product in missing_products.items()
    }


def product_list_to_dicts(
    rows,
    field_permissions=None,
    request=None,
    ensure_thumbnails=True,
    embed_thumbnails=False,
    permission_overrides=None,
    include_bom_price_changes=False,
    include_optional_groups=False,
):
    product_rows = list(rows)
    permission_cache = {} if request is not None else None
    permissions_by_row = []
    for item in product_rows:
        permissions = product_field_permissions_for_item(
            request,
            item,
            field_permissions,
            permission_cache,
        )
        if permission_overrides:
            permissions = dict(permissions or {})
            permissions.update(permission_overrides)
        permissions_by_row.append(permissions)
    commodity_rows = [
        item
        for item, permissions in zip(product_rows, permissions_by_row)
        if permissions is None or field_permission_is_visible(permissions, "commodityInfo")
    ]
    commodity_summaries = commodity_summary_map(commodity_rows)
    optional_group_payloads = (
        optional_group_payloads_for_items(
            [item for item, permissions in zip(product_rows, permissions_by_row)
             if permissions is None or field_permission_is_visible(permissions, "optionalProducts")],
            request=request,
        )
        if include_optional_groups else {}
    )
    parameter_preview_map = product_list_parameter_preview_map(product_rows)
    bom_price_change_map = (
        bom_price_change_summaries(
            [item.pk for item in product_rows],
            request_user_id(request) if request is not None else "",
        )
        if include_bom_price_changes
        else {}
    )
    return [
        product_list_to_dict(
            item,
            field_permissions=permissions,
            parameter_preview_rows=parameter_preview_map.get(str(item.pk), _PRODUCT_LIST_PARAMETER_PREVIEW_UNSET),
            embed_thumbnail=embed_thumbnails,
            commodity_summary=commodity_summaries.get(item.pk),
            bom_price_change=bom_price_change_map.get(item.pk),
            optional_groups=(
                optional_group_payloads.get(item.pk, [])
                if include_optional_groups else _PRODUCT_RELATION_PAYLOAD_UNSET
            ),
        )
        for item, permissions in zip(product_rows, permissions_by_row)
    ]


def shared_parameter_product_ids(item):
    code = text(getattr(item, "code", ""))
    product_ids = product_id_texts(
        getattr(item, "product_ids", [])
        or (getattr(item, "payload", {}) or {}).get("productIds")
    )
    if not code:
        return product_ids
    rows = ProductArchiveProductParameter.objects.filter(deleted_at__isnull=True, source_parameter_id=code)
    for parameter in rows:
        product_id = text(parameter.product_id or (parameter.payload or {}).get("productId"))
        if product_id:
            product_ids.append(product_id)
    return product_id_texts(product_ids)


def shared_parameter_related_product_ids(item):
    product_ids = product_id_texts(
        getattr(item, "product_ids", [])
        or (getattr(item, "payload", {}) or {}).get("productIds")
    )
    shared_code = text(getattr(item, "code", ""))
    if shared_code:
        for parameter in shared_parameter_product_copies(shared_code, active_only=False):
            product_ids.extend(parameter_product_id_list(parameter))
    snapshot = (getattr(item, "payload", {}) or {}).get(SHARED_PARAMETER_DELETE_SNAPSHOT_KEY)
    if isinstance(snapshot, dict):
        for row in list_value(snapshot.get("copies")):
            if isinstance(row, dict):
                product_ids.append(row.get("productId"))
    return product_id_texts(product_ids)


def parameter_to_dict(item, allowed_product_ids=None, product_ids_override=None):
    data = payload_with_id(item.payload, item.code)
    data.pop("certificateIds", None)
    product_ids = (
        shared_parameter_product_ids(item)
        if product_ids_override is None
        else product_id_texts(product_ids_override)
    )
    if allowed_product_ids is not None:
        allowed_product_ids = set(product_id_texts(allowed_product_ids))
        product_ids = [product_id for product_id in product_ids if product_id in allowed_product_ids]
    data.update({
        "id": item.code,
        "bid": item.bid,
        "tender": item.tender,
        "scheme": item.scheme,
        "tag": item.tag,
        "note": item.note,
        "productIds": product_id_ints(product_ids),
        "scope": "shared",
        "parameterScope": "shared",
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
        "revision": item_revision(item),
    })
    return data


def parameters_to_dicts(rows, allowed_product_ids=None, *, include_legacy_bindings=False):
    parameter_rows = list(rows)
    if not parameter_rows:
        return []
    product_ids_by_parameter = {
        item.code: product_id_texts(item.product_ids or (item.payload or {}).get("productIds"))
        for item in parameter_rows
    }
    bindings = ProductArchiveProductParameter.objects.filter(
        deleted_at__isnull=True,
        source_parameter_id__in=product_ids_by_parameter,
    ).values_list("id", "source_parameter_id", "product_id", "payload__productId")
    if include_legacy_bindings:
        bindings = sorted(
            chain(bindings, legacy_shared_parameter_bindings(product_ids_by_parameter)),
            key=lambda binding: binding[0],
        )
    for _, source_code, product_id, legacy_product_id in bindings:
        product_id = product_id or legacy_product_id
        if source_code in product_ids_by_parameter and product_id:
            product_ids_by_parameter[source_code].append(product_id)
    return [
        parameter_to_dict(
            item,
            allowed_product_ids,
            product_ids_override=product_ids_by_parameter.get(item.code, []),
        )
        for item in parameter_rows
    ]


def normalize_sensitive_word_value(value):
    return text(value).strip()


def sensitive_word_normalized_key(value):
    return normalize_sensitive_word_value(value).casefold()


def sensitive_word_to_dict(item):
    return {
        "id": item.id,
        "word": item.word,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "revision": item_revision(item),
    }


def save_sensitive_word_payload(payload, request, item=None):
    word = bounded_text(payload.get("word"), 255, "敏感词", required=True)
    normalized_word = bounded_text(sensitive_word_normalized_key(word), 255, "敏感词规范化结果", required=True)
    duplicates = ProductArchiveSensitiveWord.objects.filter(normalized_word=normalized_word)
    if item is not None:
        duplicates = duplicates.exclude(pk=item.pk)
    if duplicates.exists():
        raise ValueError("敏感词已存在")
    actor_id = bounded_text(request_user_id(request), 64, "操作人编号")
    if item is None:
        return ProductArchiveSensitiveWord.objects.create(
            word=word,
            normalized_word=normalized_word,
            created_by=actor_id,
            updated_by=actor_id,
        )
    item.word = word
    item.normalized_word = normalized_word
    item.updated_by = actor_id
    item.save(update_fields=["word", "normalized_word", "updated_by", "updated_at"])
    return item


def product_parameter_to_dict(item):
    product_id = product_id_int(item.product_id or (item.payload or {}).get("productId"))
    product_ids = [product_id] if product_id is not None else []
    data = payload_with_id(item.payload, item.code)
    data.pop("certificateIds", None)
    source_parameter_code = text(item.source_parameter_id or data.get("sourceParameterId"))
    scope = text(data.get("scope") or data.get("parameterScope"))
    if source_parameter_code:
        scope = "shared"
    elif scope in {"shared", "共有参数"}:
        scope = "shared"
    elif scope in {"unique", "独有参数"}:
        scope = "unique"
    else:
        scope = "shared" if source_parameter_code else "unique"
    data.update({
        "id": item.code,
        "bid": item.bid,
        "tender": item.tender,
        "scheme": item.scheme,
        "tag": item.tag,
        "note": item.note,
        "productId": product_id,
        "productIds": product_ids,
        "sourceParameterId": source_parameter_code,
        "parameterStorage": "product",
        "scope": scope,
        "parameterScope": scope,
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
        "revision": item_revision(item),
    })
    return data


def archive_parameter_to_dict(item):
    if isinstance(item, ProductArchiveProductParameter):
        return product_parameter_to_dict(item)
    return parameter_to_dict(item)


def certificate_to_dict(item):
    tags = normalize_tags(item.material_tags)
    product_ids = certificate_product_id_list(item)
    data = refresh_local_file_urls(payload_with_id(item.payload, item.code))
    data.update({
        "id": item.code,
        "name": item.name,
        "type": item.material_type,
        "productType": item.product_type,
        "materialTags": tags,
        "materialTag": "、".join(tags),
        "previewText": item.preview_text,
        "previewUrl": refresh_local_file_urls(item.preview_url),
        "previewFileName": item.preview_file_name,
        "previewFileType": item.preview_file_type,
        "expireDate": item.expire_date,
        "ownerProductId": product_id_int(item.owner_product_id),
        "productIds": product_id_ints(product_ids),
        "source": item.source,
        "status": item.status,
        "deleted": item.deleted_at is not None,
        "deletedAt": deleted_at_text(item),
        "revision": item_revision(item),
    })
    return data


def history_to_dict(item, request=None):
    data = payload_with_id(item.payload, item.code)
    actor_user_id = text(data.get("actorUserId")) or text(item.operator)
    actor_name = text(data.get("actorName")) or text(data.get("operatorName"))
    data.update({
        "id": item.code,
        "targetType": item.target_type,
        "targetId": item.target_id,
        "targetName": text(data.get("targetName")),
        "time": item.time_text,
        "action": item.action,
        "operator": item.operator,
        "summary": text(data.get("summary")) or item.action,
        "actorUserId": actor_user_id,
        "actorName": actor_name,
        "createdAt": item.created_at.isoformat(),
    })
    if request is not None and not (
        request_has_unrestricted_product_access(request)
        if item.target_type in ('product', 'priceChangeFlow')
        else request_is_product_archive_admin(request)
    ):
        data = {
            "id": item.pk,
            "targetType": item.target_type,
            "targetId": item.target_id,
            "targetName": text(data.get("targetName")),
            "time": item.time_text,
            "action": item.action,
            "summary": item.action,
            "operator": item.operator,
            "actorUserId": actor_user_id,
            "actorName": actor_name,
            "createdAt": item.created_at.isoformat(),
        }
    return data


def product_payload_kingdee_code(payload):
    """Read the only supported product business-code field."""
    source = payload if isinstance(payload, dict) else {}
    for key in ("kingdeeCode", "kingdee_code"):
        if key not in source:
            continue
        value = text(source.get(key))
        if value:
            return bounded_text(value, 128, "金蝶代码")
        # An explicitly supplied empty canonical field means clear it. The
        # caller can omit the field to preserve the existing value on PATCH.
        return ""
    return ""


def strip_product_identity_payload(data):
    result = dict(data or {})
    for key in PRODUCT_IDENTITY_PAYLOAD_KEYS:
        result.pop(key, None)
    return result


@transaction.atomic
def upsert_product(payload, *, product_pk=None, auto_generate=False, defer_optional_groups=False):
    source = dict(payload or {})
    requested_product_id = product_id_int(product_pk)
    product_attribute_supplied = any(
        key in source for key in ("productAttribute", "product_attribute")
    )

    data = normalize_product_resource_urls(source, product_id=requested_product_id)
    data.pop("imageThumb", None)
    data.pop("levelOne", None)
    data.pop("deleted", None)
    data.pop("deletedAt", None)
    data.pop("revision", None)
    data.pop(PRODUCT_DELETE_LINK_SNAPSHOT_KEY, None)
    data.pop("productAttribute", None)
    data.pop("product_attribute", None)
    # Commodity ownership and values are relational data. They are validated
    # and saved by the product endpoint transaction, never copied into the
    # generic product payload.
    for commodity_key in ("commodity", "commodityId", "commodityProductId", "commodityFields", "commodityValues"):
        data.pop(commodity_key, None)
    kingdee_keys_supplied = any(key in source for key in ("kingdeeCode", "kingdee_code"))
    kingdee_code = product_payload_kingdee_code(source)
    data = strip_product_identity_payload(data)
    data["productDomain"] = product_domain_from_payload(source)
    data["levelTwo"] = product_category_text(data.get("levelTwo"))
    data["category"] = product_category_text(data.get("category"))
    item = ProductArchiveProduct.objects.filter(pk=requested_product_id).first() if requested_product_id else None
    existing_prices = ((item.payload or {}).get("priceInfo") or {}) if item is not None else {}
    if item is not None:
        from .price_compatibility import preserve_legacy_prices_for_save
        data["priceInfo"] = preserve_legacy_prices_for_save(
            existing_prices, data.get("priceInfo") or {}, product_domain=item.product_domain,
        )
    if "levelFour" not in source and item is not None and (
        data["productDomain"], data["levelTwo"], data["category"]
    ) == (item.product_domain, item.level_two, item.category):
        data["levelFour"] = item.level_four
    else:
        data["levelFour"] = product_category_text(data.get("levelFour"))
    category_node = category_record_for_path(
        data["productDomain"],
        data["levelTwo"],
        data["category"],
        data["levelFour"],
    )
    if data["productDomain"] and ProductArchiveCategory.objects.exists() and category_node is None:
        raise ValueError("产品分类不存在，请刷新后重试")
    creating = item is None
    if item is None:
        item = ProductArchiveProduct()
    if creating:
        data = apply_default_price_factors(data)
    optional_value_supplied = (
        optional_groups_supplied(source)
        or "optionalProductIds" in source
        or "optionalProducts" in source
    )
    if optional_value_supplied:
        optional_specs = optional_groups_from_payload(
            source,
            owner_id=str(requested_product_id or item.pk or ""),
        ) or []
        optional_product_ids = product_id_texts([
            option["productId"]
            for group in optional_specs
            for option in group["items"]
        ])
        if not defer_optional_groups:
            validate_active_product_ids(optional_product_ids)
    elif item.pk:
        optional_product_ids = optional_product_ids_for_item(item)
    else:
        optional_product_ids = []
    data["optionalProductIds"] = product_id_ints(optional_product_ids)
    data.pop("optionalProducts", None)
    data.pop("optionalGroups", None)
    data.pop("optional_groups", None)
    if item.pk and not kingdee_keys_supplied:
        kingdee_code = text(item.kingdee_code)
    if item.pk and not product_attribute_supplied:
        product_attribute = normalize_product_attribute(
            getattr(item, "product_attribute", ""),
            strict=False,
        )
    else:
        raw_product_attribute = (
            source.get("productAttribute")
            if "productAttribute" in source
            else source.get("product_attribute")
        )
        product_attribute = normalize_product_attribute(
            raw_product_attribute,
            # The field was added after existing callers were written. An
            # omitted or blank value gets the model default; non-empty values
            # still have to be one of the published choices.
            strict=bool(text(raw_product_attribute)),
        )
    item.name = bounded_text(data.get("name"), 255, "产品名称")
    item.kingdee_code = kingdee_code or None
    item.short_name = bounded_text(data.get("shortName"), 255, "产品简称")
    item.model = bounded_text(data.get("model"), 255, "规格型号")
    item.brand = bounded_text(data.get("brand"), 128, "品牌")
    item.unit = bounded_text(data.get("unit"), 64, "单位")
    item.product_domain = bounded_text(data["productDomain"], 128, "产品域")
    item.level_two = bounded_text(product_category_text(data.get("levelTwo")), 128, "一级分类")
    item.category = bounded_text(product_category_text(data.get("category")), 128, "二级分类")
    item.level_four = bounded_text(data.get("levelFour"), 128, "三级分类")
    item.category_node = category_node
    item.status = bounded_text(data.get("status"), 64, "产品状态")
    item.lifecycle = bounded_text(data.get("lifecycle"), 64, "生命周期")
    item.product_attribute = product_attribute
    item.owner = ""
    item.deleted_at = None
    # Keep a canonical compatibility value in the JSON projection while the
    # database column remains the source of truth for this field.
    data["productAttribute"] = product_attribute
    item.payload = data
    item.save()
    if optional_value_supplied and not defer_optional_groups:
        apply_product_optional_groups(item, source)
    invalidate_archive_file_reference_index()
    return item


def apply_product_category_updates(product_updates):
    saved = []
    seen = set()
    for raw in list_value(product_updates):
        if not isinstance(raw, dict):
            continue
        product_id = product_id_text(raw.get("id"))
        if not product_id or product_id in seen:
            continue
        seen.add(product_id)
        item = ProductArchiveProduct.objects.select_for_update().filter(pk=int(product_id)).first()
        if item is None:
            continue
        product_domain = bounded_text(product_domain_from_payload(raw), 128, "产品域")
        level_two = bounded_text(product_category_text(raw.get("levelTwo")), 128, "一级分类")
        category = bounded_text(product_category_text(raw.get("category")), 128, "二级分类")
        level_four = bounded_text(product_category_text(raw.get("levelFour")), 128, "三级分类")
        category_node = category_record_for_path(product_domain, level_two, category, level_four)
        if category_node is None:
            raise ProductCategoryConflictError("产品必须绑定有效分类，请先调整产品分类")
        if apply_category_path_to_product(item, category_record_path(category_node), category_node):
            saved.append(item)
    return saved


def category_tree_path_maps(items):
    domains = {}
    level_twos = {}
    level_threes = {}
    for row in sanitize_category_tree_items(items):
        domain_id = text(row.get("id"))
        domain_name = product_category_text(row.get("name"))
        if domain_id and domain_name:
            domains[domain_id] = domain_name
        for child in list_value(row.get("children")):
            level_two_id = text(child.get("id"))
            level_two_name = product_category_text(child.get("name"))
            if level_two_id and domain_name and level_two_name:
                level_twos[level_two_id] = (domain_name, level_two_name)
            for grandchild in list_value(child.get("children")):
                level_three_id = text(grandchild.get("id"))
                level_three_name = product_category_text(grandchild.get("name"))
                if level_three_id and domain_name and level_two_name and level_three_name:
                    level_threes[level_three_id] = (domain_name, level_two_name, level_three_name)
    return domains, level_twos, level_threes


def category_tree_rename_updates(previous_items, next_items):
    previous_by_path = {path: key for key, path, _, _ in category_tree_path_entries(previous_items)}
    next_by_key = {key: path for key, path, _, _ in category_tree_path_entries(next_items)}
    updates = []
    for item in ProductArchiveProduct.objects.select_for_update().all().iterator():
        path = product_category_path(item)
        if not path or (path[0],) not in previous_by_path:
            continue
        next_path = ()
        for length in range(len(path), 0, -1):
            key = previous_by_path.get(path[:length])
            if key in next_by_key:
                next_path = next_by_key[key]
                break
        if next_path == path:
            continue
        values = [*next_path, "", "", "", ""][:4]
        updates.append({"id": item.pk, **dict(zip(("productDomain", "levelTwo", "category", "levelFour"), values))})
    return updates, category_domain_renames(previous_items, next_items)


def category_domain_renames(previous_items, next_items):
    previous_domains, _, _ = category_tree_path_maps(previous_items)
    next_domains, _, _ = category_tree_path_maps(next_items)
    return {
        old_name: next_domains[category_id]
        for category_id, old_name in previous_domains.items()
        if category_id in next_domains and old_name != next_domains[category_id]
    }


def remap_domain_keyed_dict(source, domain_renames):
    if not isinstance(source, dict) or not domain_renames:
        return source
    result = dict(source)
    changed = False
    for old_name, new_name in domain_renames.items():
        if not old_name or not new_name or old_name == new_name or old_name not in result:
            continue
        old_value = result.pop(old_name)
        if new_name not in result:
            result[new_name] = old_value
        changed = True
    return result if changed else source


def synchronize_domain_field_permissions(previous_items, next_items, domain_renames):
    fields = list_product_field_definitions()
    field_keys = [item["key"] for item in fields]
    previous_domains, _, _ = category_tree_path_maps(previous_items)
    next_domains, _, _ = category_tree_path_maps(next_items)
    previous_domain_names = set(previous_domains.values())
    next_domain_names = list(next_domains.values())

    config, _ = ProductArchiveDomainFieldConfig.objects.select_for_update().get_or_create(
        key="default",
        defaults={"items": {}},
    )
    config.items = {}
    config.save(update_fields=["items", "updated_at"])

    carried_domain_names = {
        domain_renames.get(domain_name, domain_name)
        for domain_name in previous_domain_names
    }.intersection(next_domain_names)
    hidden_permissions = {key: PRODUCT_FIELD_PERMISSION_HIDDEN for key in field_keys}
    system_permissions = {
        key: (
            PRODUCT_FIELD_PERMISSION_READONLY
            if key in PRODUCT_READONLY_FIELD_KEYS
            else PRODUCT_FIELD_PERMISSION_EDIT
        )
        for key in field_keys
    }
    for group in ProductArchiveFieldPermissionGroup.objects.select_for_update().all().iterator():
        scopes = dict(group.scopes or {})
        raw_managed_domains = scopes.get(PRODUCT_MANAGED_DOMAIN_SCOPE_KEY)
        if raw_managed_domains is None:
            raw_managed_domains = scopes.get(LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY)
        scopes_changed = False
        if isinstance(raw_managed_domains, list):
            next_managed_domains = canonicalize_managed_domain_scope_items(
                raw_managed_domains,
                next_domains,
            )
            if scopes.get(PRODUCT_MANAGED_DOMAIN_SCOPE_KEY) != next_managed_domains:
                scopes[PRODUCT_MANAGED_DOMAIN_SCOPE_KEY] = next_managed_domains
                scopes_changed = True
            if LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY in scopes:
                scopes.pop(LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY, None)
                scopes_changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        raw_domain_permissions = domain_permissions if isinstance(domain_permissions, dict) else {}
        remapped_permissions = remap_domain_keyed_dict(raw_domain_permissions, domain_renames)
        next_domain_permissions = {}
        for domain_name in next_domain_names:
            if group.name == PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME:
                source = system_permissions
            elif isinstance(remapped_permissions.get(domain_name), dict):
                source = remapped_permissions[domain_name]
            elif not raw_domain_permissions and domain_name in carried_domain_names:
                source = group.field_permissions if isinstance(group.field_permissions, dict) else {}
            else:
                source = hidden_permissions
            next_domain_permissions[domain_name] = {
                key: product_field_permission_from_source(source, key)
                for key in field_keys
            }
        payload["domainFieldPermissions"] = next_domain_permissions
        group.scopes = scopes
        group.payload = payload
        update_fields = ["payload", "updated_at"]
        if scopes_changed:
            update_fields.insert(0, "scopes")
        group.save(update_fields=update_fields)


def parameter_payload_scope(payload):
    scope = text((payload or {}).get("scope") or (payload or {}).get("parameterScope"))
    if scope in {"shared", "共有参数"}:
        return "shared"
    if scope in {"unique", "独有参数"}:
        return "unique"
    product_ids = unique_text_list((payload or {}).get("productIds"))
    return "shared" if len(product_ids) > 1 else "unique"


def parameter_payload_is_shared(payload):
    return parameter_payload_scope(payload) == "shared"


def product_parameter_copy_code(source_code, product_id):
    source_code = text(source_code) or "PARA"
    product_id = text(product_id) or "PRODUCT"
    base = f"{source_code}__{product_id}"
    if len(base) > 118:
        digest = hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
        base = f"{source_code[:72]}__{product_id[:24]}__{digest}"
    code = base[:128]
    index = 1
    while parameter_code_exists(code):
        suffix = f"-{index}"
        code = f"{base[:128 - len(suffix)]}{suffix}"
        index += 1
    return code


def normalize_shared_parameter_payload(payload):
    data = dict(payload)
    code = text(data.get("id"))
    data["id"] = code
    data["scope"] = "shared"
    data["parameterScope"] = "shared"
    data["productIds"] = []
    data.pop("productId", None)
    data.pop("sourceParameterId", None)
    data.pop("certificateIds", None)
    return data


def upsert_parameter(payload, *, create_only=False):
    code = bounded_text(payload.get("id"), 128, "参数编号", required=True)
    data = normalize_shared_parameter_payload({**payload, "id": code})
    data.pop("revision", None)
    values = {
        "bid": text(data.get("bid")),
        "tender": text(data.get("tender")),
        "scheme": text(data.get("scheme")),
        "tag": bounded_text(data.get("tag"), 64, "参数标签"),
        "note": text(data.get("note")),
        "product_ids": [],
        "deleted_at": None,
        "payload": data,
    }
    if create_only:
        return ProductArchiveParameter.objects.create(code=code, **values)
    item, _ = ProductArchiveParameter.objects.update_or_create(code=code, defaults=values)
    return item


def upsert_product_parameter(payload, *, create_only=False):
    code = bounded_text(payload.get("id"), 128, "参数编号", required=True)
    data = dict(payload)
    data.pop("revision", None)
    product_ids = product_id_texts(data.get("productIds"))
    product_id = product_id_int(data.get("productId") or (product_ids[0] if product_ids else ""))
    if product_id is None:
        raise ValueError("产品参数必须关联一个产品")
    product_id_text_value = str(product_id)
    validate_active_product_ids([product_id_text_value])
    source_parameter_code = bounded_text(data.get("sourceParameterId"), 128, "来源参数编号")
    existing = None if create_only else ProductArchiveProductParameter.objects.filter(code=code).first()
    if existing is not None and product_parameter_source_code(existing) and source_parameter_code != product_parameter_source_code(existing):
        raise ValueError("共有参数不能降级或更换来源参数")
    if existing is not None and parameter_payload_scope(product_parameter_to_dict(existing)) == "shared" and parameter_payload_scope(data) == "unique":
        raise ValueError("共有参数不能降级为独有参数")
    if source_parameter_code and not ProductArchiveParameter.objects.filter(
        code=source_parameter_code,
        deleted_at__isnull=True,
    ).exists():
        raise ValueError("来源共有参数不存在或已删除")
    scope = parameter_payload_scope(data)
    if source_parameter_code:
        scope = "shared"
    data["id"] = code
    data["productId"] = product_id
    data["productIds"] = [product_id]
    data["scope"] = scope
    data["parameterScope"] = scope
    data["sourceParameterId"] = source_parameter_code
    data["parameterStorage"] = "product"
    data.pop("certificateIds", None)
    values = {
        "product_id": product_id,
        "source_parameter_id": source_parameter_code or None,
        "bid": text(data.get("bid")),
        "tender": text(data.get("tender")),
        "scheme": text(data.get("scheme")),
        "tag": bounded_text(data.get("tag"), 64, "参数标签"),
        "note": text(data.get("note")),
        "deleted_at": None,
        "payload": data,
    }
    if create_only:
        return ProductArchiveProductParameter.objects.create(code=code, **values)
    item, _ = ProductArchiveProductParameter.objects.update_or_create(code=code, defaults=values)
    return item


def upsert_parameter_for_archive_payload(payload):
    if parameter_payload_is_shared(payload):
        shared = upsert_parameter(payload)
        product_parameters = []
        for product_id in unique_text_list(payload.get("productIds")):
            product_payload = dict(payload)
            product_payload["id"] = product_parameter_copy_code(shared.code, product_id)
            product_payload["sourceParameterId"] = shared.code
            product_payload["productId"] = product_id
            product_payload["productIds"] = [product_id]
            product_payload["scope"] = "unique"
            product_payload["parameterScope"] = "unique"
            product_parameters.append(upsert_product_parameter(product_payload))
        return shared, product_parameters
    return None, [upsert_product_parameter(payload)]


def upsert_certificate(payload):
    code = bounded_text(payload.get("id"), 128, "证书编号", required=True)
    data = canonicalize_local_file_urls(dict(payload))
    data.pop("revision", None)
    data["id"] = code
    data["type"] = normalize_certificate_type(data.get("type"))
    tags = normalize_tags(data.get("materialTags") or data.get("materialTag"))
    data["materialTags"] = tags
    data["materialTag"] = "、".join(tags)
    product_ids = normalize_certificate_product_ids(data)
    product_id_values = product_id_ints(product_ids)
    data["productIds"] = product_id_values
    data["ownerProductId"] = product_id_values[0] if product_id_values else None
    data["previewUrl"] = normalize_resource_url(
        data.get("previewUrl"),
        allow_image_data=True,
        allow_pdf_data=True,
    )
    data["previewFileName"] = text(data.get("previewFileName"))
    data["previewFileType"] = text(data.get("previewFileType"))
    if data["previewUrl"]:
        kind = certificate_attachment_kind(data["previewUrl"], data["previewFileName"], data["previewFileType"])
        if not kind:
            raise ValueError("证书附件仅支持图片、PDF")
    else:
        data["previewFileName"] = ""
        data["previewFileType"] = ""
    item, _ = ProductArchiveCertificate.objects.update_or_create(
        code=code,
        defaults={
            "name": bounded_text(data.get("name"), 255, "证书名称"),
            "material_type": bounded_text(data["type"], 64, "证书类型"),
            "product_type": bounded_text(data.get("productType"), 128, "产品类型"),
            "material_tags": tags,
            "preview_text": text(data.get("previewText")),
            "preview_url": data["previewUrl"],
            "preview_file_name": bounded_text(data["previewFileName"], 500, "附件名称"),
            "preview_file_type": bounded_text(data["previewFileType"], 128, "附件类型"),
            "expire_date": bounded_text(data.get("expireDate"), 64, "有效期"),
            "owner_product_id": product_id_int(data.get("ownerProductId")),
            "product_ids": product_id_values,
            "source": bounded_text(data.get("source"), 64, "证书来源"),
            "status": bounded_text(data.get("status"), 64, "证书状态"),
            "deleted_at": None,
            "payload": data,
        },
    )
    sync_certificate_product_bindings(item, product_id_values, data.get("ownerProductId"))
    invalidate_archive_file_reference_index()
    return item


def upsert_history(payload):
    code = bounded_text(text(payload.get("id")) or timestamp_code("H"), 128, "历史记录编号", required=True)
    data = dict(payload)
    data["id"] = code
    if not text(data.get("time")):
        data["time"] = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
    target_type = bounded_text(data.get("targetType"), 64, "历史目标类型")
    target_id = bounded_text(data.get("targetId"), 128, "历史目标编号")
    time_text = bounded_text(data.get("time"), 64, "历史时间")
    action = bounded_text(data.get("action"), 255, "历史操作")
    operator = bounded_text(data.get("operator"), 128, "历史操作人")
    data.update({
        "targetType": target_type,
        "targetId": target_id,
        "time": time_text,
        "action": action,
        "operator": operator,
    })
    item, _ = ProductArchiveHistory.objects.update_or_create(
        code=code,
        defaults={
            "target_type": target_type,
            "target_id": target_id,
            "time_text": time_text,
            "action": action,
            "operator": operator,
            "payload": data,
        },
    )
    return item


def archive_history_operator(request):
    actor_user_id, actor_name = request_actor_profile(request)
    return actor_name or actor_user_id or "系统"


def record_archive_history(request, target_type, target_id, action, summary="", target_name=""):
    actor_user_id, actor_name = request_actor_profile(request)
    operator = actor_name or actor_user_id or "系统"
    if len(operator) > 128:
        operator = actor_user_id or operator[:128]
    return upsert_history({
        "targetType": target_type,
        "targetId": target_id,
        "targetName": target_name,
        "action": action,
        "summary": summary or action,
        "operator": operator,
        "actorUserId": actor_user_id,
        "actorName": actor_name,
    })


def record_product_bom_price_change(
    request,
    product,
    before_payload,
    after_payload,
    *,
    change_note="",
):
    actor_user_id, actor_name = request_actor_profile(request)
    return record_bom_price_change(
        product,
        before_payload,
        after_payload,
        changed_by=actor_user_id,
        changed_by_name=actor_name,
        read_by_user_id=request_user_id(request),
        change_note=change_note,
    )


def flattened_history_values(value, prefix=""):
    result = {}
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"deletedAt", "createdAt", "updatedAt", "revision", PRODUCT_DELETE_LINK_SNAPSHOT_KEY}:
                continue
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            result.update(flattened_history_values(child, child_prefix))
        return result
    result[prefix] = value
    return result


def record_archive_mutation(request, target_type, item, action, before=None, after=None):
    target_name = archive_item_history_name(target_type, item)
    before_values = flattened_history_values(before or {})
    after_values = flattened_history_values(after or {})
    lines = []
    for key in sorted(set(before_values) | set(after_values)):
        previous = before_values.get(key)
        current = after_values.get(key)
        if previous == current:
            continue
        lines.append(archive_history_change_line(key, previous, current))
        if len(lines) >= 40:
            lines.append("【变更详情】其余字段已省略")
            break
    title = f"{action}「{target_name}」"
    return record_archive_history(
        request,
        target_type,
        item.pk if target_type == "product" else item.code,
        action,
        archive_history_summary(title, lines),
        target_name,
    )


def history_queryset_for_request(request):
    queryset = ProductArchiveHistory.objects.all()
    if request_has_unrestricted_product_access(request):
        return queryset
    visible_product_ids = filter_product_queryset_by_managed_domains(
        ProductArchiveProduct.objects.all(),
        request,
    ).values_list("pk", flat=True)
    visible_product_ids = [str(value) for value in visible_product_ids]
    permissions = effective_product_field_permissions(request)
    allowed = Q(target_type="product", target_id__in=visible_product_ids)
    from .domains.context import current_domain
    if current_domain() is not None:
        allowed |= Q(target_type="productListView")
    if request_is_product_archive_admin(request):
        # This branch only runs for a shared administrator after the split.
        # Keep shared-module audits without including other domains' histories.
        from django.db.models.expressions import RawSQL
        allowed |= Q(pk__in=RawSQL(
            'SELECT id FROM pa_identity.product_archive_history WHERE domain_slug=%s', ['_shared'],
        ))
    if field_permission_is_visible(permissions, "parameterInfo"):
        visible_product_parameter_ids = ProductArchiveProductParameter.objects.filter(
            product_id__in=product_id_ints(visible_product_ids),
        ).values_list("code", flat=True)
        allowed |= Q(
            target_type="parameter",
            target_id__in=visible_templates(ProductArchiveParameter.objects.all(), request).values_list("code", flat=True),
        )
        allowed |= Q(target_type="parameter", target_id__in=visible_product_parameter_ids)
    if field_permission_is_visible(permissions, "certificateInfo"):
        visible_certificate_ids = filter_certificate_queryset_by_managed_domains(
            ProductArchiveCertificate.objects.all(),
            request,
        ).values_list("code", flat=True)
        allowed |= Q(target_type="certificate", target_id__in=visible_certificate_ids)
    return queryset.filter(allowed)


def soft_delete_archive_item(request, item, target_type, action):
    if item.deleted_at is None:
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at", "updated_at"])
    target_name = archive_item_history_name(target_type, item)
    summary = archive_history_summary(f"{action}「{target_name}」", [archive_history_change_line("状态", "正常", "回收站")])
    target_id = item.pk if target_type == "product" else item.code
    return record_archive_history(request, target_type, target_id, action, summary, target_name)


def product_parameter_source_code(parameter):
    return text(parameter.source_parameter_id or (parameter.payload or {}).get("sourceParameterId"))


def shared_parameter_product_copies(shared_code, active_only=True):
    rows = ProductArchiveProductParameter.objects.all()
    if active_only:
        rows = rows.filter(deleted_at__isnull=True)
    return [parameter for parameter in rows if product_parameter_source_code(parameter) == shared_code]


def sync_shared_parameter_product_copy_content(shared_parameter):
    if shared_parameter is None:
        return [], []
    shared_code = text(shared_parameter.code)
    if not shared_code:
        return [], []
    shared_payload = parameter_to_dict(shared_parameter)
    updated_parameters = []
    affected_product_ids = []
    for parameter in shared_parameter_product_copies(shared_code):
        product_id = text(parameter.product_id or (parameter.payload or {}).get("productId"))
        if not product_id:
            continue
        payload = dict(shared_payload)
        payload.update({
            "id": parameter.code,
            "productId": product_id,
            "productIds": [product_id],
            "sourceParameterId": shared_code,
            "parameterStorage": "product",
            "scope": "shared",
            "parameterScope": "shared",
        })
        updated_parameters.append(upsert_product_parameter(payload))
        affected_product_ids.append(product_id)
    return updated_parameters, unique_text_list(affected_product_ids)


def remove_parameter_ids_from_product_orders(parameter_ids):
    ids = set(unique_text_list(parameter_ids))
    if not ids:
        return []
    updated_products = []
    for product in ProductArchiveProduct.objects.all():
        payload = dict(product.payload or {})
        current_order = [text(item) for item in list_value(payload.get("parameterOrder")) if text(item)]
        next_order = [item for item in current_order if item not in ids]
        if next_order == current_order:
            continue
        payload["parameterOrder"] = next_order
        product.payload = payload
        product.save(update_fields=["payload", "updated_at"])
        updated_products.append(refresh_product_parameter_preview(product))
    return updated_products


def replace_parameter_id_in_product_orders(old_code, new_code):
    old_code = text(old_code)
    new_code = text(new_code)
    if not old_code or not new_code or old_code == new_code:
        return []
    updated_products = []
    for product in ProductArchiveProduct.objects.all():
        payload = dict(product.payload or {})
        current_order = [text(item) for item in list_value(payload.get("parameterOrder")) if text(item)]
        if old_code not in current_order:
            continue
        next_order = []
        seen = set()
        for item in current_order:
            next_item = new_code if item == old_code else item
            if next_item in seen:
                continue
            seen.add(next_item)
            next_order.append(next_item)
        payload["parameterOrder"] = next_order
        product.payload = payload
        product.save(update_fields=["payload", "updated_at"])
        updated_products.append(refresh_product_parameter_preview(product))
    return updated_products


def parameter_snapshot_history_lines(parameter):
    lines = []
    for label, value in (
        ("投标参数", getattr(parameter, "bid", "")),
        ("招标参数", getattr(parameter, "tender", "")),
        ("方案参数", getattr(parameter, "scheme", "")),
        ("备注", getattr(parameter, "note", "")),
    ):
        if text(value):
            lines.append(archive_history_detail_line(label, value))
    return lines


def soft_delete_shared_parameter_with_bindings(request, item):
    before_payload = parameter_to_dict(item)
    linked_parameters = shared_parameter_product_copies(item.code)
    linked_parameter_ids = [parameter.code for parameter in linked_parameters]
    direct_product_ids = unique_text_list(item.product_ids or (item.payload or {}).get("productIds"))
    linked_product_ids = [
        product_id
        for parameter in linked_parameters
        for product_id in parameter_product_id_list(parameter)
    ]
    affected_product_ids = unique_text_list([*direct_product_ids, *linked_product_ids])
    binding_snapshot = {
        "copies": [
            {"id": parameter.code, "productId": product_id_int(parameter.product_id)}
            for parameter in linked_parameters
        ],
        "productOrders": {
            str(product.pk): list_value((product.payload or {}).get("parameterOrder"))
            for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(affected_product_ids))
        },
    }
    now = timezone.now()
    if item.deleted_at is None:
        item.deleted_at = now
    item.product_ids = []
    item.payload = {
        **(item.payload or {}),
        "productIds": [],
        SHARED_PARAMETER_DELETE_SNAPSHOT_KEY: binding_snapshot,
    }
    item.save(update_fields=["deleted_at", "product_ids", "payload", "updated_at"])
    for parameter in linked_parameters:
        if parameter.deleted_at is None:
            parameter.deleted_at = now
            parameter.save(update_fields=["deleted_at", "updated_at"])
    remove_parameter_ids_from_product_orders([item.code, *linked_parameter_ids])
    target_name = archive_item_history_name("parameter", item)
    lines = [archive_history_change_line("状态", "正常", "回收站")]
    if affected_product_ids:
        lines.append(f"【解绑关系】解除关联产品 {len(affected_product_ids)} 个")
    if linked_parameter_ids:
        lines.append(f"【产品参数】移入回收站 {len(linked_parameter_ids)} 条")
    history_item = record_archive_history(
        request,
        "parameter",
        item.code,
        "删除参数",
        archive_history_summary(f"删除参数「{target_name}」", lines),
        target_name,
    )
    record_parameter_product_history_changes(
        request,
        before_payload,
        parameter_to_dict(item),
        removed_action="删除参数",
    )
    return history_item, linked_parameters, affected_product_ids


def restore_shared_parameter_with_bindings(request, item):
    snapshot = (item.payload or {}).get(SHARED_PARAMETER_DELETE_SNAPSHOT_KEY)
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    restored_parameters = []
    affected_product_ids = []
    for row in list_value(snapshot.get("copies")):
        if not isinstance(row, dict):
            continue
        parameter = ProductArchiveProductParameter.objects.filter(code=text(row.get("id"))).first()
        product_id = product_id_int(row.get("productId"))
        if parameter is None or product_id is None:
            continue
        if not ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).exists():
            continue
        parameter.product_id = product_id
        parameter.source_parameter_id = item.code
        parameter.deleted_at = None
        parameter.payload = {
            **(parameter.payload or {}),
            "productId": product_id,
            "productIds": [product_id],
            "sourceParameterId": item.code,
            "scope": "shared",
            "parameterScope": "shared",
        }
        parameter.save(update_fields=[
            "product_id",
            "source_parameter_id",
            "deleted_at",
            "payload",
            "updated_at",
        ])
        restored_parameters.append(parameter)
        affected_product_ids.append(str(product_id))

    product_orders = snapshot.get("productOrders") if isinstance(snapshot.get("productOrders"), dict) else {}
    for product_id, original_order in product_orders.items():
        product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
        if product is None:
            continue
        payload = dict(product.payload or {})
        current_order = unique_text_list(payload.get("parameterOrder"))
        valid_restored_ids = {
            parameter.code for parameter in restored_parameters if product_id_text(parameter.product_id) == product_id
        }
        for index, parameter_id in enumerate(unique_text_list(original_order)):
            if parameter_id not in valid_restored_ids or parameter_id in current_order:
                continue
            current_order.insert(min(index, len(current_order)), parameter_id)
        payload["parameterOrder"] = current_order
        product.payload = payload
        product.save(update_fields=["payload", "updated_at"])

    payload = dict(item.payload or {})
    payload.pop(SHARED_PARAMETER_DELETE_SNAPSHOT_KEY, None)
    item.payload = payload
    item.save(update_fields=["payload", "updated_at"])
    history_item = restore_archive_item(request, item, "parameter", "恢复参数")
    related_products = refresh_product_parameter_previews_for_product_ids(affected_product_ids)
    record_parameter_product_history_changes(
        request,
        {},
        parameter_to_dict(item),
        added_action="恢复参数",
    )
    return history_item, restored_parameters, related_products


def restore_archive_item(request, item, target_type, action):
    if item.deleted_at is not None:
        item.deleted_at = None
        item.save(update_fields=["deleted_at", "updated_at"])
    target_name = archive_item_history_name(target_type, item)
    summary = archive_history_summary(f"{action}「{target_name}」", [archive_history_change_line("状态", "回收站", "正常")])
    return record_archive_history(request, target_type, item.code, action, summary, target_name)


def archive_history_summary(title, lines=None):
    clean_lines = [text(line) for line in (lines or []) if text(line)]
    return "\n".join([text(title), *clean_lines]) if clean_lines else text(title)


def archive_history_display(value):
    if value is None:
        return "-"
    if isinstance(value, list):
        parts = [archive_history_display(item) for item in value]
        return "、".join(part for part in parts if part and part != "-") or "-"
    if isinstance(value, dict):
        parts = [text(value.get(key)) for key in ("name", "id", "type", "tag", "label") if text(value.get(key))]
        return " / ".join(parts) or (json.dumps(value, ensure_ascii=False, sort_keys=True) if value else "-")
    value_text = text(value)
    return value_text or "-"


def archive_history_change_line(label, before, after):
    return f"【{label}】{archive_history_display(before)} > {archive_history_display(after)}"


def archive_history_detail_line(label, value):
    return f"【{label}】{archive_history_display(value)}"


def archive_item_history_name(target_type, item):
    if target_type == "parameter":
        return text(getattr(item, "code", "")) or "参数"
    if target_type == "certificate":
        return text(getattr(item, "name", "")) or text(getattr(item, "code", "")) or "证书材料"
    return (
        text(getattr(item, "name", ""))
        or text(getattr(item, "short_name", ""))
        or text(getattr(item, "kingdee_code", ""))
        or text(getattr(item, "pk", ""))
        or "产品档案"
    )


def related_product_history_targets(product_ids):
    ids = product_id_texts(product_ids)
    products_by_id = {
        str(product.pk): product
        for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(ids))
    }
    return [
        (
            product_id,
            archive_item_history_name("product", products_by_id[product_id])
            if product_id in products_by_id else product_id,
        )
        for product_id in ids
    ]


def record_related_product_histories(request, product_ids, action, subject_name, lines=None):
    history_items = []
    summary = archive_history_summary(f"{action}「{text(subject_name)}」", lines)
    for product_id, product_name in related_product_history_targets(product_ids):
        history_items.append(record_archive_history(
            request,
            "product",
            product_id,
            action,
            summary,
            product_name,
        ))
    return history_items


def parameter_product_history_detail_lines(payload):
    payload = payload if isinstance(payload, dict) else {}
    tags = normalize_tags(payload.get("tags") or payload.get("tag"))
    lines = []
    if text(payload.get("scope")):
        lines.append(archive_history_detail_line("参数类型", payload.get("scope")))
    if tags:
        lines.append(archive_history_detail_line("参数类别", "、".join(tags)))
    for key, label in (
        ("scheme", "方案参数"),
        ("tender", "招标参数"),
        ("bid", "投标参数"),
        ("note", "备注"),
    ):
        if text(payload.get(key)):
            lines.append(archive_history_detail_line(label, payload.get(key)))
    return lines


def parameter_product_history_change_lines(before, after):
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    lines = []
    for key, label in (
        ("id", "参数编号"),
        ("scope", "参数类型"),
        ("sourceParameterId", "来源共有参数"),
    ):
        if text(before.get(key)) != text(after.get(key)):
            lines.append(archive_history_change_line(label, before.get(key), after.get(key)))
    before_tags = "、".join(normalize_tags(before.get("tags") or before.get("tag")))
    after_tags = "、".join(normalize_tags(after.get("tags") or after.get("tag")))
    if before_tags != after_tags:
        lines.append(archive_history_change_line("参数类别", before_tags, after_tags))
    for key, label in (
        ("scheme", "方案参数"),
        ("tender", "招标参数"),
        ("bid", "投标参数"),
        ("note", "备注"),
    ):
        if text(before.get(key)) != text(after.get(key)):
            lines.append(archive_history_change_line(label, before.get(key), after.get(key)))
    return lines


def record_parameter_product_history_changes(
    request,
    before,
    after,
    *,
    added_action="绑定参数",
    removed_action="取消绑定参数",
):
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    before_ids = unique_text_list(before.get("productIds"))
    after_ids = unique_text_list(after.get("productIds"))
    before_set = set(before_ids)
    after_set = set(after_ids)
    added_ids = [product_id for product_id in after_ids if product_id not in before_set]
    removed_ids = [product_id for product_id in before_ids if product_id not in after_set]
    common_ids = [product_id for product_id in after_ids if product_id in before_set]
    subject_name = text(after.get("id") or before.get("id")) or "参数"
    history_items = []
    if added_ids:
        change_label = "恢复绑定" if added_action == "恢复参数" else "新增绑定"
        history_items.extend(record_related_product_histories(
            request,
            added_ids,
            added_action,
            subject_name,
            [
                archive_history_detail_line("参数变更", change_label),
                *parameter_product_history_detail_lines(after),
            ],
        ))
    if removed_ids:
        change_label = "移入回收站" if removed_action == "删除参数" else "取消绑定"
        history_items.extend(record_related_product_histories(
            request,
            removed_ids,
            removed_action,
            subject_name,
            [
                archive_history_detail_line("参数变更", change_label),
                *parameter_product_history_detail_lines(before),
            ],
        ))
    change_lines = parameter_product_history_change_lines(before, after)
    if common_ids and change_lines:
        history_items.extend(record_related_product_histories(
            request,
            common_ids,
            "更新参数",
            subject_name,
            change_lines,
        ))
    return history_items


def certificate_product_history_change_lines(before, after):
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    lines = []
    for key, label in (
        ("id", "证书编号"),
        ("name", "材料名称"),
        ("type", "证书类型"),
        ("productType", "产品类型"),
        ("expireDate", "过期时间"),
        ("status", "状态"),
        ("source", "来源"),
        ("previewText", "材料说明"),
        ("ownerProductId", "归属产品"),
    ):
        if text(before.get(key)) != text(after.get(key)):
            lines.append(archive_history_change_line(label, before.get(key), after.get(key)))
    before_attachment = (
        text(canonicalize_local_file_urls(before.get("previewUrl"))),
        text(before.get("previewFileName")),
        text(before.get("previewFileType")),
    )
    after_attachment = (
        text(canonicalize_local_file_urls(after.get("previewUrl"))),
        text(after.get("previewFileName")),
        text(after.get("previewFileType")),
    )
    if before_attachment != after_attachment:
        lines.append(archive_history_change_line(
            "材料附件",
            before_attachment[1] or before_attachment[0],
            after_attachment[1] or after_attachment[0],
        ))
    before_tags = "、".join(normalize_tags(before.get("materialTags") or before.get("materialTag")))
    after_tags = "、".join(normalize_tags(after.get("materialTags") or after.get("materialTag")))
    if before_tags != after_tags:
        lines.append(archive_history_change_line("材料标签", before_tags, after_tags))
    return lines


def record_certificate_product_history_changes(
    request,
    before,
    after,
    *,
    added_action="绑定证书材料",
    removed_action="取消绑定证书材料",
):
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    before_ids = unique_text_list(before.get("productIds"))
    after_ids = unique_text_list(after.get("productIds"))
    before_set = set(before_ids)
    after_set = set(after_ids)
    added_ids = [product_id for product_id in after_ids if product_id not in before_set]
    removed_ids = [product_id for product_id in before_ids if product_id not in after_set]
    common_ids = [product_id for product_id in after_ids if product_id in before_set]
    subject_name = text(after.get("name") or before.get("name") or after.get("id") or before.get("id")) or "证书材料"
    history_items = []
    if added_ids:
        change_label = "恢复绑定" if added_action == "恢复证书材料" else "新增绑定"
        history_items.extend(record_related_product_histories(
            request,
            added_ids,
            added_action,
            subject_name,
            [archive_history_detail_line("证书材料", f"{change_label}：{subject_name}")],
        ))
    if removed_ids:
        change_label = "移入回收站" if removed_action == "删除证书材料" else "取消绑定"
        history_items.extend(record_related_product_histories(
            request,
            removed_ids,
            removed_action,
            subject_name,
            [archive_history_detail_line("证书材料", f"{change_label}：{subject_name}")],
        ))
    change_lines = certificate_product_history_change_lines(before, after)
    if common_ids and change_lines:
        history_items.extend(record_related_product_histories(
            request,
            common_ids,
            "更新证书材料",
            subject_name,
            change_lines,
        ))
    return history_items


def remap_parameter_product_id(old_id, new_id):
    old_id = product_id_int(old_id)
    new_id = product_id_int(new_id)
    if old_id is None or new_id is None:
        return
    for parameter in ProductArchiveProductParameter.objects.filter(product_id=old_id):
        parameter.product_id = new_id
        parameter.payload = {**(parameter.payload or {}), "productId": new_id, "productIds": [new_id]}
        parameter.save(update_fields=["product_id", "payload", "updated_at"])


def remove_parameter_product_id(product_id):
    product_id = product_id_int(product_id)
    if product_id is None:
        return
    for parameter in ProductArchiveProductParameter.objects.filter(product_id=product_id):
        parameter.product_id = None
        parameter.payload = {**(parameter.payload or {}), "productId": None, "productIds": []}
        parameter.save(update_fields=["product_id", "payload", "updated_at"])


def remap_certificate_owner_product(old_id, new_id):
    old_id = product_id_text(old_id)
    new_id = product_id_text(new_id)
    for certificate in ProductArchiveCertificate.objects.all():
        original_ids = certificate_product_id_list(certificate)
        product_ids = [new_id if value == old_id else value for value in original_ids]
        owner_product_id = new_id if product_id_text(certificate.owner_product_id) == old_id else product_id_text(certificate.owner_product_id)
        if old_id in original_ids or owner_product_id == new_id:
            product_ids = product_id_texts(product_ids)
            if owner_product_id and owner_product_id not in product_ids:
                product_ids.insert(0, owner_product_id)
            product_id_values = product_id_ints(product_ids)
            certificate.product_ids = product_id_values
            certificate.owner_product_id = product_id_int(owner_product_id or (product_ids[0] if product_ids else ""))
            certificate.payload = {
                **(certificate.payload or {}),
                "productIds": product_id_values,
                "ownerProductId": certificate.owner_product_id,
            }
            certificate.save(update_fields=["product_ids", "owner_product_id", "payload", "updated_at"])


def clear_certificate_owner_product(product_id):
    product_id = product_id_text(product_id)
    for certificate in ProductArchiveCertificate.objects.all():
        original_ids = certificate_product_id_list(certificate)
        product_ids = [value for value in original_ids if value != product_id]
        owner_product_id = "" if product_id_text(certificate.owner_product_id) == product_id else product_id_text(certificate.owner_product_id)
        if product_ids != original_ids or owner_product_id != product_id_text(certificate.owner_product_id):
            if owner_product_id and owner_product_id not in product_ids:
                product_ids.insert(0, owner_product_id)
            if not owner_product_id:
                owner_product_id = product_ids[0] if product_ids else ""
            product_id_values = product_id_ints(product_ids)
            certificate.product_ids = product_id_values
            certificate.owner_product_id = product_id_int(owner_product_id)
            certificate.payload = {
                **certificate.payload,
                "productIds": product_id_values,
                "ownerProductId": certificate.owner_product_id,
            }
            certificate.save(update_fields=["product_ids", "owner_product_id", "payload", "updated_at"])


def parameter_product_id_list(parameter):
    if isinstance(parameter, ProductArchiveProductParameter):
        product_id = product_id_text(parameter.product_id or (parameter.payload or {}).get("productId"))
        return [product_id] if product_id else []
    return product_id_texts(parameter.product_ids or parameter.payload.get("productIds"))


def certificate_product_id_list(certificate):
    bindings = list(certificate.product_bindings.all())
    if bindings:
        owner_bindings = [binding for binding in bindings if binding.is_owner]
        other_bindings = [binding for binding in bindings if not binding.is_owner]
        product_ids = [binding.product_id for binding in [*owner_bindings, *other_bindings]]
        return product_id_texts(product_ids)
    product_ids = product_id_texts(certificate.product_ids or (certificate.payload or {}).get("productIds"))
    owner_product_id = product_id_text(certificate.owner_product_id or (certificate.payload or {}).get("ownerProductId"))
    if owner_product_id and owner_product_id not in product_ids:
        product_ids.insert(0, owner_product_id)
    return product_ids


def sync_certificate_product_bindings(certificate, product_ids, owner_product_id=""):
    product_ids = product_id_texts(product_ids)
    owner_product_id = product_id_text(owner_product_id)
    ProductArchiveCertificateProduct.objects.filter(certificate_id=certificate.code).delete()
    ProductArchiveCertificateProduct.objects.bulk_create([
        ProductArchiveCertificateProduct(
            certificate_id=certificate.code,
            product_id=int(product_id),
            is_owner=product_id == owner_product_id,
            sort_order=index,
        )
        for index, product_id in enumerate(product_ids)
    ])


def product_link_snapshot(product_id, parameter_rows=None, certificate_rows=None):
    product_id = product_id_text(product_id)
    parameters = []
    certificates = []
    parameter_rows = ProductArchiveProductParameter.objects.all() if parameter_rows is None else parameter_rows
    certificate_rows = ProductArchiveCertificate.objects.all() if certificate_rows is None else certificate_rows
    for parameter in parameter_rows:
        product_ids = parameter_product_id_list(parameter)
        if product_id in product_ids:
            parameters.append({"id": parameter.code, "productIds": product_id_ints(product_ids)})
    for certificate in certificate_rows:
        product_ids = certificate_product_id_list(certificate)
        owner_product_id = product_id_text(certificate.owner_product_id or (certificate.payload or {}).get("ownerProductId"))
        if product_id in product_ids or owner_product_id == product_id:
            certificates.append({
                "id": certificate.code,
                "productIds": product_id_ints(product_ids),
                "ownerProductId": product_id_int(owner_product_id),
            })
    return {"parameters": parameters, "certificates": certificates}


def has_product_link_snapshot(snapshot):
    return bool(list_value((snapshot or {}).get("parameters")) or list_value((snapshot or {}).get("certificates")))


def product_link_snapshot_counts(snapshot):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    return len(list_value(snapshot.get("parameters"))), len(list_value(snapshot.get("certificates")))


def save_parameter_product_ids(parameter, product_ids):
    product_ids = product_id_texts(product_ids)
    if isinstance(parameter, ProductArchiveProductParameter):
        product_id = product_id_int(product_ids[0]) if product_ids else None
        parameter.product_id = product_id
        parameter.payload = {
            **(parameter.payload or {}),
            "productId": product_id,
            "productIds": [product_id] if product_id is not None else [],
        }
        parameter.save(update_fields=["product_id", "payload", "updated_at"])
        return
    product_id_values = product_id_ints(product_ids)
    parameter.product_ids = product_id_values
    parameter.payload = {**(parameter.payload or {}), "productIds": product_id_values}
    parameter.save(update_fields=["product_ids", "payload", "updated_at"])


def save_certificate_product_ids(certificate, product_ids, owner_product_id=None):
    product_ids = product_id_texts(product_ids)
    owner_product_id = product_id_text(owner_product_id)
    if owner_product_id and owner_product_id not in product_ids:
        product_ids.insert(0, owner_product_id)
    if not owner_product_id:
        owner_product_id = product_ids[0] if product_ids else ""
    product_id_values = product_id_ints(product_ids)
    certificate.product_ids = product_id_values
    certificate.owner_product_id = product_id_int(owner_product_id)
    certificate.payload = {
        **(certificate.payload or {}),
        "productIds": product_id_values,
        "ownerProductId": certificate.owner_product_id,
    }
    certificate.save(update_fields=["product_ids", "owner_product_id", "payload", "updated_at"])
    sync_certificate_product_bindings(certificate, product_ids, owner_product_id)


def merge_product_id_from_snapshot(current_ids, snapshot_ids, product_id):
    current_ids = product_id_texts(current_ids)
    snapshot_ids = product_id_texts(snapshot_ids)
    product_id = product_id_text(product_id)
    if product_id not in snapshot_ids or product_id in current_ids:
        return current_ids
    merged = []
    for snapshot_product_id in snapshot_ids:
        if snapshot_product_id == product_id or snapshot_product_id in current_ids:
            merged.append(snapshot_product_id)
    for current_product_id in current_ids:
        if current_product_id not in merged:
            merged.append(current_product_id)
    return merged


def unlink_product_references(product_id, parameter_rows=None, certificate_rows=None):
    product_id = product_id_text(product_id)
    updated_parameters = []
    updated_certificates = []
    parameter_rows = ProductArchiveProductParameter.objects.all() if parameter_rows is None else parameter_rows
    certificate_rows = ProductArchiveCertificate.objects.all() if certificate_rows is None else certificate_rows
    for parameter in parameter_rows:
        current_ids = parameter_product_id_list(parameter)
        next_ids = [value for value in current_ids if value != product_id]
        if next_ids != current_ids:
            save_parameter_product_ids(parameter, next_ids)
            updated_parameters.append(parameter)
    for certificate in certificate_rows:
        current_ids = certificate_product_id_list(certificate)
        next_ids = [value for value in current_ids if value != product_id]
        owner_product_id = "" if product_id_text(certificate.owner_product_id) == product_id else product_id_text(certificate.owner_product_id)
        if next_ids != current_ids or owner_product_id != product_id_text(certificate.owner_product_id):
            save_certificate_product_ids(certificate, next_ids, owner_product_id)
            updated_certificates.append(certificate)
    return updated_parameters, updated_certificates


def restore_product_references(product_id, snapshot, parameters_by_code=None, certificates_by_code=None):
    updated_parameters = []
    updated_certificates = []
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    for parameter_snapshot in list_value(snapshot.get("parameters")):
        if not isinstance(parameter_snapshot, dict):
            continue
        parameter_code = text(parameter_snapshot.get("id"))
        parameter = (
            parameters_by_code.get(parameter_code)
            if parameters_by_code is not None
            else ProductArchiveProductParameter.objects.filter(code=parameter_code).first()
        )
        if parameter is None:
            continue
        current_ids = parameter_product_id_list(parameter)
        next_ids = merge_product_id_from_snapshot(current_ids, parameter_snapshot.get("productIds"), product_id)
        if next_ids != current_ids:
            save_parameter_product_ids(parameter, next_ids)
            updated_parameters.append(parameter)
    for certificate_snapshot in list_value(snapshot.get("certificates")):
        if not isinstance(certificate_snapshot, dict):
            continue
        certificate_code = text(certificate_snapshot.get("id"))
        certificate = (
            certificates_by_code.get(certificate_code)
            if certificates_by_code is not None
            else ProductArchiveCertificate.objects.filter(code=certificate_code).first()
        )
        if certificate is None:
            continue
        current_ids = certificate_product_id_list(certificate)
        next_ids = merge_product_id_from_snapshot(current_ids, certificate_snapshot.get("productIds"), product_id)
        owner_product_id = product_id_text(certificate.owner_product_id)
        snapshot_owner_product_id = product_id_text(certificate_snapshot.get("ownerProductId"))
        if snapshot_owner_product_id == product_id_text(product_id):
            owner_product_id = product_id_text(product_id)
        if next_ids != current_ids or owner_product_id != product_id_text(certificate.owner_product_id):
            save_certificate_product_ids(certificate, next_ids, owner_product_id)
            updated_certificates.append(certificate)
    return updated_parameters, updated_certificates


def product_related_payload(request, parameters=None, certificates=None, products=None):
    parameters = parameters or []
    certificates = certificates or []
    products = products or []
    permissions = effective_product_field_permissions(request)
    related = {}
    if field_permission_is_visible(permissions, "parameterInfo"):
        related["parameters"] = [archive_parameter_to_dict(item) for item in parameters]
    if field_permission_is_visible(permissions, "certificateInfo"):
        related["certificates"] = [certificate_to_dict(item) for item in certificates]
    if products:
        related["products"] = product_list_to_dicts(products, request=request, ensure_thumbnails=True)
    return related


def soft_delete_product_archive_item(request, item, parameter_rows=None, certificate_rows=None):
    payload = dict(item.payload or {})
    snapshot = product_link_snapshot(item.pk, parameter_rows, certificate_rows)
    if has_product_link_snapshot(snapshot):
        payload[PRODUCT_DELETE_LINK_SNAPSHOT_KEY] = snapshot
    else:
        payload.pop(PRODUCT_DELETE_LINK_SNAPSHOT_KEY, None)
    if item.deleted_at is None:
        item.deleted_at = timezone.now()
    item.payload = payload
    item.save(update_fields=["deleted_at", "payload", "updated_at"])
    replace_recycled_representative_product(item)
    updated_parameters, updated_certificates = unlink_product_references(
        item.pk,
        parameter_rows,
        certificate_rows,
    )
    target_name = archive_item_history_name("product", item)
    parameter_count, certificate_count = product_link_snapshot_counts(snapshot)
    lines = [archive_history_change_line("状态", "正常", "回收站")]
    if parameter_count:
        lines.append(f"【关联参数】解除绑定 {parameter_count} 条")
    if certificate_count:
        lines.append(f"【关联证书】解除绑定 {certificate_count} 条")
    summary = archive_history_summary(f"删除产品档案「{target_name}」", lines)
    history_item = record_archive_history(request, "product", item.pk, "删除产品档案", summary, target_name)
    return history_item, updated_parameters, updated_certificates


def restore_product_archive_item(request, item, parameters_by_code=None, certificates_by_code=None, *, category_before=None):
    payload = dict(item.payload or {})
    snapshot = payload.get(PRODUCT_DELETE_LINK_SNAPSHOT_KEY)
    updated_parameters, updated_certificates = restore_product_references(
        item.pk,
        snapshot,
        parameters_by_code,
        certificates_by_code,
    )
    payload.pop(PRODUCT_DELETE_LINK_SNAPSHOT_KEY, None)
    if item.deleted_at is not None:
        item.deleted_at = None
    item.payload = payload
    item.save(update_fields=["deleted_at", "payload", "updated_at"])
    refresh_product_parameter_preview(item)
    target_name = archive_item_history_name("product", item)
    parameter_count, certificate_count = product_link_snapshot_counts(snapshot)
    lines = [archive_history_change_line("状态", "回收站", "正常")]
    if category_before is not None:
        old_category = " / ".join(value for value in category_before.values() if value)
        new_category = " / ".join(product_category_path(item))
        if old_category != new_category:
            lines.append(archive_history_change_line("产品分类", old_category, new_category))
    if parameter_count:
        lines.append(f"【关联参数】恢复绑定 {parameter_count} 条")
    if certificate_count:
        lines.append(f"【关联证书】恢复绑定 {certificate_count} 条")
    summary = archive_history_summary(f"恢复产品档案「{target_name}」", lines)
    history_item = record_archive_history(request, "product", item.pk, "恢复产品档案", summary, target_name)
    return history_item, updated_parameters, updated_certificates


def remap_history_target(target_type, old_code, new_code):
    for history in ProductArchiveHistory.objects.filter(target_type=target_type, target_id=old_code):
        history.target_id = new_code
        history.payload = {**history.payload, "targetId": new_code}
        history.save(update_fields=["target_id", "payload", "updated_at"])


def bootstrap_payload(request=None, initial=False):
    initial = bool(initial)
    category_revision, category_items = category_configuration_snapshot()
    field_permissions = effective_product_field_permissions(request) if request is not None else None
    product_rows = ProductArchiveProduct.objects.filter(deleted_at__isnull=True)
    if request is not None:
        product_rows = filter_product_queryset_by_managed_domains(product_rows, request)
    product_rows = sort_product_rows_for_listing(product_rows, category_items)
    parameter_visible = field_permissions is None or field_permission_is_visible(field_permissions, "parameterInfo")
    certificate_visible = field_permissions is None or field_permission_is_visible(field_permissions, "certificateInfo")
    managed_domains = effective_product_managed_domain_names(request) if request is not None else None
    allowed_product_ids = None if managed_domains is None else {
        str(value)
        for value in ProductArchiveProduct.objects.filter(product_domain__in=managed_domains).values_list("pk", flat=True)
    }
    parameters_payload = []
    if parameter_visible and not initial:
        product_parameter_rows = ProductArchiveProductParameter.objects.filter(deleted_at__isnull=True)
        if managed_domains is not None:
            product_parameter_rows = product_parameter_rows.filter(product__product_domain__in=managed_domains)
        parameters_payload = [
            *parameters_to_dicts(
                visible_templates(ProductArchiveParameter.objects.filter(deleted_at__isnull=True), request),
                allowed_product_ids,
            ),
            *[product_parameter_to_dict(item) for item in product_parameter_rows],
        ]
    certificates_payload = []
    if certificate_visible and not initial:
        certificate_rows = filter_certificate_queryset_by_managed_domains(
            ProductArchiveCertificate.objects.filter(deleted_at__isnull=True),
            request,
        )
        certificates_payload = [certificate_to_dict(item) for item in certificate_rows]
    products_payload = product_directory_to_dicts(
        product_rows,
        field_permissions=field_permissions,
        request=request,
    ) if initial else products_to_dict(
        product_rows,
        field_permissions=field_permissions,
        request=request,
        ensure_thumbnails=True,
    )
    return {
        "ok": True,
        "products": products_payload,
        "certificates": certificates_payload,
        "parameters": parameters_payload,
        "history": [] if initial else [history_to_dict(item, request) for item in history_queryset_for_request(request)[:300]],
        "categories": category_items,
        "categoryRevision": category_revision,
        "categoryDeleteMode": "blockInUse",
        "categoryMaxDepth": 4,
        "loaded": {
            "products": True,
            "productDetails": not initial,
            "parameters": (not parameter_visible) or (not initial),
            "certificates": (not certificate_visible) or (not initial),
            "history": not initial,
        },
        "productFieldPermissions": product_field_permission_payload(request) if request is not None else {
            "fields": list_product_field_definitions(),
            "groups": list_product_permission_groups(),
            "effective": {},
            "labels": PRODUCT_FIELD_PERMISSION_LABELS,
            "canManage": True,
        },
        "priceFactorDefaults": price_factor_defaults_payload(request),
        "bomGroupSettings": bom_group_settings_payload(request) if request is not None else {
            "revision": configuration_revision_value(PRODUCT_BOM_GROUP_CONFIGURATION_KEY),
            "groups": list_bom_groups(),
            "canManage": True,
        },
        "bomPermissionSettings": bom_permission_settings_payload(request) if request is not None else {
            "revision": configuration_revision_value(PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY),
            "permissions": [
                {"key": "administrator", "name": "管理员", "scopes": normalize_bom_permission_scopes({})},
                {"key": "viewer", "name": "普通人员", "scopes": normalize_bom_permission_scopes({})},
            ],
            "automaticAdministratorScopes": normalize_bom_group_scopes({}),
            "canManage": True,
            "canMaintain": True,
            "canView": True,
        },
    }


def current_category_tree_items():
    items = category_tree_from_records()
    return items if items else legacy_category_tree_items()


def product_listing_category_sort_maps(category_items=None):
    """Build the configured order for each level of the product category tree."""
    orders = ({}, {}, {}, {})
    items = category_items if category_items is not None else current_category_tree_items()
    for _, path, level, sort_order in category_tree_path_entries(items):
        orders[level - 1].setdefault(path[0] if level == 1 else path, sort_order)
    return orders


def product_listing_a1_price(item):
    payload = getattr(item, "payload", None)
    price_info = payload.get("priceInfo") if isinstance(payload, dict) else None
    raw_price = price_info.get("a1Approved") if isinstance(price_info, dict) else None
    if raw_price is None or isinstance(raw_price, bool):
        return None
    raw_text = text(raw_price).replace(",", "").replace("，", "").strip()
    if not raw_text:
        return None
    try:
        price = Decimal(raw_text)
    except (InvalidOperation, TypeError, ValueError):
        return None
    return price if price.is_finite() else None


def product_listing_sort_key(item, category_sort_maps):
    domain_orders, level_two_orders, level_three_orders, level_four_orders = category_sort_maps
    domain_name = product_category_text(getattr(item, "product_domain", ""))
    level_two_name = product_category_text(getattr(item, "level_two", ""))
    level_three_name = product_category_text(getattr(item, "category", ""))
    level_four_name = product_category_text(getattr(item, "level_four", ""))
    missing_category_order = 2**31 - 1
    price = product_listing_a1_price(item)
    product_name = text(getattr(item, "name", "")).casefold()
    return (
        domain_orders.get(domain_name, missing_category_order),
        level_two_orders.get((domain_name, level_two_name), missing_category_order),
        level_three_orders.get(
            (domain_name, level_two_name, level_three_name),
            missing_category_order,
        ),
        level_four_orders.get((domain_name, level_two_name, level_three_name, level_four_name), missing_category_order),
        # Unknown or stale category paths still have a deterministic fallback.
        domain_name.casefold(),
        level_two_name.casefold(),
        level_three_name.casefold(),
        level_four_name.casefold(),
        1 if not product_name else 0,
        product_name,
        1 if price is None else 0,
        -price if price is not None else Decimal("0"),
        str(getattr(item, "pk", "")).casefold(),
        getattr(item, "pk", 0),
    )


def sort_product_rows_for_listing(rows, category_items=None):
    category_sort_maps = product_listing_category_sort_maps(category_items)
    return sorted(
        list(rows),
        key=lambda item: product_listing_sort_key(item, category_sort_maps),
    )


def product_listing_ordered_queryset(queryset, category_items=None):
    domain_orders, level_two_orders, level_three_orders, level_four_orders = product_listing_category_sort_maps(category_items)
    missing_category_order = 2**31 - 1
    integer_field = IntegerField()

    def category_order_case(conditions):
        return Case(
            *[
                When(**{**lookups, "then": Value(order)})
                for lookups, order in conditions
            ],
            default=Value(missing_category_order),
            output_field=integer_field,
        )

    price_text = Cast(
        KeyTextTransform("a1Approved", KeyTextTransform("priceInfo", F("payload"))),
        output_field=CharField(),
    )
    normalized_price_text = Trim(Replace(
        Replace(
            price_text,
            Value(","),
            Value(""),
            output_field=CharField(),
        ),
        Value("，"),
        Value(""),
        output_field=CharField(),
    ))
    price_field = DecimalField(max_digits=1000, decimal_places=100)
    queryset = queryset.annotate(
        _listing_domain_order=category_order_case([
            ({"product_domain": domain_name}, order)
            for domain_name, order in domain_orders.items()
        ]),
        _listing_level_two_order=category_order_case([
            ({"product_domain": domain_name, "level_two": level_two_name}, order)
            for (domain_name, level_two_name), order in level_two_orders.items()
        ]),
        _listing_level_three_order=category_order_case([
            ({
                "product_domain": domain_name,
                "level_two": level_two_name,
                "category": level_three_name,
            }, order)
            for (domain_name, level_two_name, level_three_name), order in level_three_orders.items()
        ]),
        _listing_level_four_order=category_order_case([
            ({"product_domain": path[0], "level_two": path[1], "category": path[2], "level_four": path[3]}, order)
            for path, order in level_four_orders.items()
        ]),
        _listing_level_four_name=Lower("level_four"),
        _listing_domain_name=Lower("product_domain"),
        _listing_level_two_name=Lower("level_two"),
        _listing_level_three_name=Lower("category"),
        _listing_product_name=Lower("name"),
        _listing_product_name_missing=Case(
            When(name="", then=Value(1)),
            default=Value(0),
            output_field=integer_field,
        ),
        _listing_price_text=normalized_price_text,
        _listing_pk_text=Cast("pk", output_field=CharField()),
    ).annotate(
        _listing_price=Case(
            When(
                _listing_price_text__regex=(
                    r"^[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?)|(?:\.[0-9]+))"
                    r"(?:[eE][+-]?[0-9]+)?$"
                ),
                then=Cast(F("_listing_price_text"), output_field=price_field),
            ),
            default=Value(None),
            output_field=price_field,
        ),
    ).annotate(
        _listing_price_missing=Case(
            When(_listing_price__isnull=True, then=Value(1)),
            default=Value(0),
            output_field=integer_field,
        ),
    )
    return queryset.order_by(
        "_listing_domain_order",
        "_listing_level_two_order",
        "_listing_level_three_order",
        "_listing_level_four_order",
        "_listing_domain_name",
        "_listing_level_two_name",
        "_listing_level_three_name",
        "_listing_level_four_name",
        "_listing_product_name_missing",
        "_listing_product_name",
        "_listing_price_missing",
        F("_listing_price").desc(),
        "_listing_pk_text",
        "pk",
    )


def paginated_product_rows_payload(request, rows, serializer):
    try:
        page = max(1, int(request.GET.get("page") or 1))
        page_size = max(1, min(500, int(request.GET.get("pageSize") or 100)))
    except (TypeError, ValueError):
        raise ValueError("分页参数无效")
    total = len(rows)
    start = (page - 1) * page_size
    return {
        "items": serializer(rows[start:start + page_size]),
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    }


def paginated_product_queryset_payload(request, queryset, serializer, category_items=None):
    try:
        page = max(1, int(request.GET.get("page") or 1))
        page_size = max(1, min(500, int(request.GET.get("pageSize") or 100)))
    except (TypeError, ValueError):
        raise ValueError("分页参数无效")
    total = queryset.count()
    start = (page - 1) * page_size
    rows = list(product_listing_ordered_queryset(queryset, category_items)[start:start + page_size])
    return {
        "items": serializer(rows),
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    }


def require_product_archive_permission_admin(request):
    if request_is_product_archive_admin(request):
        return None
    return json_response({"ok": False, "error": "只有管理员可以设置产品模块权限"}, status=403)


def validate_permission_settings_shape(fields, groups, domain_field_config):
    if len(fields) > 500:
        raise ValueError("自定义字段数量不能超过500个")
    if len(groups) > 200:
        raise ValueError("权限组数量不能超过200个")
    if any(not isinstance(field, dict) for field in fields):
        raise ValueError("fields 数组中的每一项都必须是对象")
    if domain_field_config is not None:
        if not isinstance(domain_field_config, dict):
            raise ValueError("domainFieldConfig 必须是对象")
        if "enabledByDomain" in domain_field_config and not isinstance(domain_field_config.get("enabledByDomain"), dict):
            raise ValueError("enabledByDomain 必须是对象")
    for group in groups:
        if not isinstance(group.get("fieldPermissions", {}), dict):
            raise ValueError("fieldPermissions 必须是对象")
        domain_permissions = group.get("domainFieldPermissions", {})
        if not isinstance(domain_permissions, dict) or any(not isinstance(value, dict) for value in domain_permissions.values()):
            raise ValueError("domainFieldPermissions 必须是按产品域组织的对象")
        scopes = group.get("scopes", {})
        if not isinstance(scopes, dict):
            raise ValueError("scopes 必须是对象")
        if scopes.get("roles"):
            raise ValueError("产品档案权限不再支持角色范围")
        for scope_key in ("departments", "employees", "excludedEmployees", PRODUCT_MANAGED_DOMAIN_SCOPE_KEY, LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY):
            if scope_key not in scopes:
                continue
            items = scopes.get(scope_key)
            if not isinstance(items, list):
                raise ValueError(f"{scope_key} 必须是数组")
            if any(not isinstance(item, dict) for item in items):
                raise ValueError(f"{scope_key} 数组中的每一项都必须是对象")
            id_keys = {
                "departments": ("id", "deptId", "targetId"),
                "employees": ("id", "userId", "targetId"),
                "excludedEmployees": ("id", "userId", "targetId"),
                PRODUCT_MANAGED_DOMAIN_SCOPE_KEY: ("id", "domainId", "categoryId", "targetId"),
                LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY: ("id", "domainId", "categoryId", "targetId"),
            }[scope_key]
            scope_ids = []
            for item in items:
                item_id = next((text(item.get(key)) for key in id_keys if text(item.get(key))), "")
                if not item_id:
                    raise ValueError(f"{scope_key} 中存在缺少编号的项目")
                scope_ids.append(item_id)
            if len(scope_ids) != len(set(scope_ids)):
                raise ValueError(f"{scope_key} 中存在重复项目")


@csrf_exempt
def product_field_permissions(request):
    if request.method == "GET":
        return json_response({"ok": True, **product_field_permission_payload(request)})
    if request.method not in {"POST", "PUT"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请刷新后重试")
        return bad_request("请求数据格式错误")
    if not isinstance(payload.get("fields"), list) or not isinstance(payload.get("groups"), list):
        return bad_request("权限保存必须包含完整的 fields 和 groups 数组")
    fields = payload["fields"]
    groups = payload["groups"]
    if any(not isinstance(group, dict) for group in groups):
        return bad_request("groups 数组中的每一项都必须是对象")
    if not groups and payload.get("confirmEmptyGroups") is not True:
        return bad_request("清空全部权限组需要明确确认")
    try:
        validate_permission_settings_shape(fields, groups, payload.get("domainFieldConfig"))
        actor = bounded_text(request_user_id(request), 64, "操作人编号")
        group_names = [
            bounded_text(text(group.get("name")) or f"权限组{index + 1}", 128, "权限组名称", required=True)
            for index, group in enumerate(groups)
        ]
        normalized_group_names = [name.casefold() for name in group_names]
        if len(normalized_group_names) != len(set(normalized_group_names)):
            raise ValueError("权限组名称不能重复")
        group_sort_orders = [
            bounded_sort_order(group.get("sortOrder"), index, "权限组排序值")
            for index, group in enumerate(groups)
        ]
        custom_field_keys = [
            normalize_custom_product_field_payload(field, 1000 + index)["key"]
            for index, field in enumerate(fields)
            if not field.get("isSystem") and field.get("key") not in SYSTEM_PRODUCT_FIELD_KEYS
        ]
        if len(custom_field_keys) != len(set(custom_field_keys)):
            raise ValueError("自定义字段标识不能重复")
        current_system_groups = list(ProductArchiveFieldPermissionGroup.objects.filter(
            name=PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
        ).order_by("id"))
        if len(current_system_groups) > 1:
            return bad_request("系统管理员权限组数据异常，请联系管理员处理", status=409)
        current_system_group = current_system_groups[0] if current_system_groups else None
        incoming_system_groups = [
            group for group in groups
            if text(group.get("name")) == PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME
        ]
        if len(incoming_system_groups) != 1:
            return bad_request("必须保留且只能保留一个系统管理员权限组")
        incoming_system_group = incoming_system_groups[0]
        if incoming_system_group.get("enabled") is False:
            return bad_request("系统管理员权限组不能停用")
        if current_system_group is not None:
            current_group_id = text(current_system_group.id)
            renamed_current_group = next(
                (
                    group for group in groups
                    if text(group.get("id")) == current_group_id
                    and text(group.get("name")) != PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME
                ),
                None,
            )
            if renamed_current_group is not None:
                return bad_request("系统管理员权限组不能改名")
        category_by_id, _, _ = product_domain_name_lookup()
        normalized_group_scopes = []
        for group in groups:
            scopes = normalize_permission_scopes(group.get("scopes"))
            managed_scope_items = scopes[PRODUCT_MANAGED_DOMAIN_SCOPE_KEY]
            current_managed_scope_items = []
            stale_managed_scope_items = []
            for item in managed_scope_items:
                item_id = item["id"]
                if item_id in category_by_id:
                    current_managed_scope_items.append({"id": item_id, "name": category_by_id[item_id]})
                else:
                    stale_managed_scope_items.append(item)
            # A removed domain must not block all permission edits. When current
            # domains are also selected, stale entries can be discarded. If every
            # selected domain was removed, retain the tombstones so an empty scope
            # cannot be misinterpreted as access to every domain.
            scopes[PRODUCT_MANAGED_DOMAIN_SCOPE_KEY] = (
                current_managed_scope_items or stale_managed_scope_items
            )
            normalized_group_scopes.append(scopes)
        has_auth_scopes = any(
            scopes[scope_key]
            for scopes in normalized_group_scopes
            for scope_key in ("departments", "employees", "excludedEmployees")
        )
        supplied_org_revision = payload.get("orgRevision")
        if has_auth_scopes:
            if supplied_org_revision in (None, ""):
                return bad_request("缺少 Auth 组织架构版本，请重新打开权限设置")
            try:
                expected_org_revision = int(supplied_org_revision)
            except (TypeError, ValueError):
                raise ValueError("orgRevision 必须是整数")
            department_rows, employees, current_org_revision = get_auth_organization_snapshot()
            if expected_org_revision != current_org_revision:
                return bad_request("Auth 组织架构已更新，请重新打开权限设置", status=409)
            department_ids = {
                text(item.get("deptId") or item.get("id"))
                for item in department_rows
                if isinstance(item, dict)
            }
            employee_ids = {
                text(item.get("userId") or item.get("id"))
                for item in employees
                if isinstance(item, dict)
            }
            for scopes in normalized_group_scopes:
                if any(item["id"] not in department_ids for item in scopes["departments"]):
                    return bad_request("权限组中包含已不存在的部门，请重新选择", status=409)
                if any(
                    item["id"] not in employee_ids
                    for scope_key in ("employees", "excludedEmployees")
                    for item in scopes[scope_key]
                ):
                    return bad_request("权限组中包含已不存在的人员，请重新选择", status=409)
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_PERMISSION_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            for index, field in enumerate(fields):
                if not isinstance(field, dict) or field.get("isSystem") or field.get("key") in SYSTEM_PRODUCT_FIELD_KEYS:
                    continue
                definition = normalize_custom_product_field_payload(field, 1000 + index)
                if field.get("deleted") is True or field.get("enabled") is False:
                    ProductArchiveFieldDefinition.objects.filter(
                        key=definition["key"],
                        is_system=False,
                    ).update(enabled=False)
                    continue
                ProductArchiveFieldDefinition.objects.update_or_create(
                    key=definition["key"],
                    defaults={
                        "label": definition["label"],
                        "field_type": definition["field_type"],
                        "is_system": False,
                        "enabled": True,
                        "sort_order": definition["sort_order"],
                        "payload": definition["payload"],
                    },
                )
            current_fields = list_product_field_definitions()
            field_keys = [item["key"] for item in current_fields]
            save_domain_field_config(
                (payload.get("domainFieldConfig") or {}).get("enabledByDomain") if isinstance(payload.get("domainFieldConfig"), dict) else {},
                current_fields,
            )

            locked_system_groups = list(ProductArchiveFieldPermissionGroup.objects.select_for_update().filter(
                name=PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
            ).order_by("id"))
            if len(locked_system_groups) > 1:
                return bad_request("系统管理员权限组数据异常，请联系管理员处理", status=409)
            system_group = locked_system_groups[0] if locked_system_groups else None
            view_permission_key = PRODUCT_VIEW_MANAGEMENT_PERMISSION_KEY
            domain_names = current_product_domain_names()
            # Older permission screens replace the group matrix without the
            # desktop view capability. Preserve grants for the same group ID
            # when such a client omits the key. Explicit hidden still revokes.
            previous_groups = {
                str(group.pk): group
                for group in ProductArchiveFieldPermissionGroup.objects.exclude(
                    pk=system_group.pk if system_group is not None else None,
                )
            }
            # Earlier clients omit exclusions from a full replacement payload.
            # Only an explicit empty list clears a previously saved exclusion.
            for group, scopes in zip(groups, normalized_group_scopes):
                if "excludedEmployees" in group.get("scopes", {}):
                    continue
                previous = system_group if group is incoming_system_group else previous_groups.get(text(group.get("id")))
                if previous is not None:
                    scopes["excludedEmployees"] = normalize_permission_scopes(previous.scopes)["excludedEmployees"]
            ProductArchiveFieldPermissionGroup.objects.exclude(
                pk=system_group.pk if system_group is not None else None,
            ).delete()
            system_field_permissions = {
                key: (
                    PRODUCT_FIELD_PERMISSION_READONLY
                    if key in PRODUCT_READONLY_FIELD_KEYS
                    else PRODUCT_FIELD_PERMISSION_EDIT
                )
                for key in field_keys
            }
            system_domain_permissions = {
                domain_name: dict(system_field_permissions)
                for domain_name in domain_names
            }
            system_defaults = {
                "name": PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME,
                "enabled": True,
                "scopes": normalized_group_scopes[groups.index(incoming_system_group)],
                "field_permissions": system_field_permissions,
                "sort_order": 0,
                "updated_by": actor,
                "payload": {"domainFieldPermissions": system_domain_permissions},
            }
            if system_group is None:
                system_group = ProductArchiveFieldPermissionGroup.objects.create(
                    created_by=actor,
                    **system_defaults,
                )
            else:
                for key, value in system_defaults.items():
                    setattr(system_group, key, value)
                system_group.save(update_fields=[
                    "name",
                    "enabled",
                    "scopes",
                    "field_permissions",
                    "sort_order",
                    "updated_by",
                    "payload",
                    "updated_at",
                ])
            for index, group in enumerate(groups):
                name = group_names[index]
                if name == PRODUCT_ARCHIVE_SYSTEM_ADMIN_GROUP_NAME:
                    continue
                raw_domain_permissions = group.get("domainFieldPermissions", {})
                domain_field_permissions = normalize_group_domain_field_permissions(
                    raw_domain_permissions,
                    domain_names,
                    field_keys,
                )
                previous = previous_groups.get(text(group.get("id")))
                for domain_name, permissions in domain_field_permissions.items():
                    if view_permission_key not in raw_domain_permissions.get(domain_name, {}) and previous is not None:
                        source = group_domain_field_permission_source(previous, domain_name, field_keys)
                        permissions[view_permission_key] = product_field_permission_from_source(source, view_permission_key)
                ProductArchiveFieldPermissionGroup.objects.create(
                    name=name,
                    enabled=bool(group.get("enabled", True)),
                    scopes=normalized_group_scopes[index],
                    field_permissions=normalize_group_field_permissions(group.get("fieldPermissions")),
                    sort_order=group_sort_orders[index],
                    created_by=actor,
                    updated_by=actor,
                    payload={"domainFieldPermissions": domain_field_permissions},
                )
            advance_configuration_revision(configuration_state)
    except (TypeError, ValueError) as exc:
        return bad_request(str(exc))
    invalidate_request_product_permission_context(request)
    return json_response({"ok": True, **product_field_permission_payload(request)})


def flatten_department_ids(rows):
    result = []
    for row in rows:
        result.append(str(row.get("deptId")))
        result.extend(flatten_department_ids(row.get("children") or []))
    return [item for item in result if item]


@csrf_exempt
def product_field_permission_directory(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    try:
        department_rows, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return json_response({
            "ok": False,
            "error": str(exc),
            "message": "Auth 组织架构暂时不可用，请稍后重试",
        }, status=exc.status_code)
    departments = build_department_tree(department_rows)
    return json_response({
        "ok": True,
        "departments": departments,
        "departmentIds": flatten_department_ids(departments),
        "employees": employees,
        "orgRevision": org_revision,
        "canManage": True,
    })


@csrf_exempt
def price_factor_defaults(request):
    if request.method == "GET":
        return json_response({"ok": True, **price_factor_defaults_payload(request)})
    if request.method != "PUT":
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    factors = payload.get("factors")
    if not isinstance(factors, dict):
        return bad_request("默认系数格式错误")
    try:
        normalized = {
            model_key: normalize_price_factor_default(factors.get(payload_key), label)
            for payload_key, model_key, label, _default_value in PRODUCT_PRICE_FACTOR_DEFAULT_FIELDS
        }
    except ValueError as exc:
        return bad_request(str(exc))
    with transaction.atomic():
        configuration_state, conflict = lock_configuration_revision(
            payload,
            PRODUCT_PRICE_FACTOR_DEFAULT_CONFIGURATION_KEY,
        )
        if conflict is not None:
            return conflict
        record = price_factor_default_record(for_update=True)
        for model_key, value in normalized.items():
            setattr(record, model_key, value)
        record.updated_by = request_user_id(request)
        record.save(update_fields=[*normalized.keys(), "updated_by", "updated_at"])
        revision = advance_configuration_revision(configuration_state)
    return json_response({
        "ok": True,
        **price_factor_defaults_payload(request, record=record, revision=revision),
    })


@csrf_exempt
def price_review_preferences(request):
    if request.method not in {"GET", "PUT"}:
        return method_not_allowed()
    user_id = request_user_id(request)
    if not user_id:
        return bad_request("无法识别当前用户", status=401)

    if request.method == "GET":
        stored = ProductArchivePriceReviewPreference.objects.filter(user_id=user_id).first()
        hidden_fields = stored.hidden_fields if stored is not None else []
        hidden_field_set = {
            key for key in (hidden_fields if isinstance(hidden_fields, list) else [])
            if isinstance(key, str)
        }
        normalized_hidden_fields = [
            key for key in PRICE_REVIEW_CONFIGURABLE_FIELD_KEYS
            if key in hidden_field_set
        ]
        return json_response({"ok": True, "hiddenFields": normalized_hidden_fields})

    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    hidden_fields = payload.get("hiddenFields")
    if not isinstance(hidden_fields, list):
        return bad_request("hiddenFields 必须是数组")
    if any(not isinstance(key, str) for key in hidden_fields):
        return bad_request("hiddenFields 只能包含价格字段标识")
    unknown_fields = sorted(set(hidden_fields) - PRICE_REVIEW_CONFIGURABLE_FIELD_KEY_SET)
    if unknown_fields:
        return bad_request(f"包含不支持的价格字段：{', '.join(unknown_fields)}")
    hidden_field_set = set(hidden_fields)
    normalized_hidden_fields = [
        key for key in PRICE_REVIEW_CONFIGURABLE_FIELD_KEYS
        if key in hidden_field_set
    ]
    preference, _created = ProductArchivePriceReviewPreference.objects.update_or_create(
        user_id=user_id,
        defaults={"hidden_fields": normalized_hidden_fields},
    )
    return json_response({"ok": True, "hiddenFields": list(preference.hidden_fields or [])})


def normalize_product_list_hidden_fields(value):
    if not isinstance(value, list):
        raise ValueError("hiddenFields 必须是数组")
    if len(value) > PRODUCT_LIST_PREFERENCE_MAX_HIDDEN_FIELDS:
        raise ValueError(f"hiddenFields 最多包含{PRODUCT_LIST_PREFERENCE_MAX_HIDDEN_FIELDS}个字段")
    result = []
    seen = set()
    for raw_key in value:
        if not isinstance(raw_key, str):
            raise ValueError("hiddenFields 只能包含字段标识")
        key = raw_key.strip()
        if not key:
            raise ValueError("字段标识不能为空")
        if len(key) > PRODUCT_LIST_PREFERENCE_MAX_FIELD_KEY_LENGTH:
            raise ValueError(f"字段标识不能超过{PRODUCT_LIST_PREFERENCE_MAX_FIELD_KEY_LENGTH}个字符")
        if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in key):
            raise ValueError("字段标识格式错误")
        if key in seen:
            continue
        seen.add(key)
        result.append(key)
    return result


@csrf_exempt
def product_list_preferences(request):
    if request.method not in {"GET", "PUT"}:
        return method_not_allowed()
    user_id = request_user_id(request)
    if not user_id:
        return bad_request("无法识别当前用户", status=401)

    if request.method == "GET":
        stored = ProductArchiveProductListPreference.objects.filter(user_id=user_id).first()
        try:
            hidden_fields = normalize_product_list_hidden_fields(
                stored.hidden_fields if stored is not None else [],
            )
        except ValueError:
            hidden_fields = []
        return json_response({"ok": True, "hiddenFields": hidden_fields})

    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        hidden_fields = normalize_product_list_hidden_fields(payload.get("hiddenFields"))
    except ValueError as exc:
        return bad_request(str(exc))
    preference, _created = ProductArchiveProductListPreference.objects.update_or_create(
        user_id=user_id,
        defaults={"hidden_fields": hidden_fields},
    )
    return json_response({"ok": True, "hiddenFields": list(preference.hidden_fields or [])})


@csrf_exempt
def bom_permissions(request):
    if request.method == "GET":
        return json_response({"ok": True, **bom_permission_settings_payload(request)})
    if request.method not in {"POST", "PUT"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请刷新后重试")
        return bad_request("请求数据格式错误")
    try:
        permissions = normalize_bom_permission_payload(payload)
        has_auth_scopes = any(
            scopes[scope_key]
            for scopes in permissions.values()
            for scope_key in ("departments", "employees", "excludedEmployees")
        )
        current_org_revision = None
        if has_auth_scopes:
            supplied_org_revision = payload.get("orgRevision")
            if supplied_org_revision in (None, ""):
                return bad_request("缺少 Auth 组织架构版本，请重新打开BOM权限")
            try:
                expected_org_revision = int(supplied_org_revision)
            except (TypeError, ValueError):
                raise ValueError("orgRevision 必须是整数")
            department_rows, employees, current_org_revision = get_auth_organization_snapshot()
            if expected_org_revision != current_org_revision:
                return bad_request("Auth 组织架构已更新，请重新打开BOM权限", status=409)
            department_ids = {
                text(item.get("deptId") or item.get("id"))
                for item in department_rows
                if isinstance(item, dict)
            }
            employee_ids = {
                text(item.get("userId") or item.get("id"))
                for item in employees
                if isinstance(item, dict)
            }
            if any(
                item["id"] not in department_ids
                for scopes in permissions.values()
                for item in scopes["departments"]
            ):
                return bad_request("BOM权限中包含已不存在的部门，请重新选择", status=409)
            if any(
                item["id"] not in employee_ids
                for scopes in permissions.values()
                for scope_key in ("employees", "excludedEmployees")
                for item in scopes[scope_key]
            ):
                return bad_request("BOM权限中包含已不存在的人员，请重新选择", status=409)
        actor = bounded_text(request_user_id(request), 64, "操作人编号")
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            record = bom_permission_record(lock=True)
            record.administrator_scopes = permissions["administrator"]
            record.viewer_scopes = permissions["viewer"]
            record.updated_by = actor
            record.save(update_fields=["administrator_scopes", "viewer_scopes", "updated_by", "updated_at"])
            advance_configuration_revision(configuration_state)
    except AuthOrgClientError as exc:
        return json_response({
            "ok": False,
            "error": str(exc),
            "message": "Auth 组织架构暂时不可用，请稍后重试",
        }, status=exc.status_code)
    except (TypeError, ValueError) as exc:
        return bad_request(str(exc))
    response_payload = bom_permission_settings_payload(request)
    if current_org_revision is not None:
        response_payload["orgRevision"] = current_org_revision
    return json_response({"ok": True, **response_payload})


@csrf_exempt
def bom_groups(request):
    if request.method == "GET":
        return json_response({"ok": True, **bom_group_settings_payload(request)})
    if request.method not in {"POST", "PUT"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请刷新后重试")
        return bad_request("请求数据格式错误")
    if not isinstance(payload.get("groups"), list):
        return bad_request("BOM分组保存必须包含完整的 groups 数组")
    try:
        groups = normalize_bom_group_payload_groups(payload["groups"])
        has_auth_scopes = any(
            group["scopes"][scope_key]
            for group in groups
            for scope_key in ("departments", "employees")
        )
        current_org_revision = None
        if has_auth_scopes:
            supplied_org_revision = payload.get("orgRevision")
            if supplied_org_revision in (None, ""):
                return bad_request("缺少 Auth 组织架构版本，请重新打开BOM分组设置")
            try:
                expected_org_revision = int(supplied_org_revision)
            except (TypeError, ValueError):
                raise ValueError("orgRevision 必须是整数")
            department_rows, employees, current_org_revision = get_auth_organization_snapshot()
            if expected_org_revision != current_org_revision:
                return bad_request("Auth 组织架构已更新，请重新打开BOM分组设置", status=409)
            department_ids = {
                text(item.get("deptId") or item.get("id"))
                for item in department_rows
                if isinstance(item, dict)
            }
            employee_ids = {
                text(item.get("userId") or item.get("id"))
                for item in employees
                if isinstance(item, dict)
            }
            for group in groups:
                if any(item["id"] not in department_ids for item in group["scopes"]["departments"]):
                    return bad_request("BOM分组中包含已不存在的部门，请重新选择", status=409)
                if any(item["id"] not in employee_ids for item in group["scopes"]["employees"]):
                    return bad_request("BOM分组中包含已不存在的人员，请重新选择", status=409)
        actor = bounded_text(request_user_id(request), 64, "操作人编号")
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_BOM_GROUP_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            ProductArchiveBomGroup.objects.all().delete()
            for index, group in enumerate(groups):
                ProductArchiveBomGroup.objects.create(
                    name=group["name"],
                    scopes=group["scopes"],
                    sort_order=group["sortOrder"] if group["sortOrder"] is not None else index,
                    created_by=actor,
                    updated_by=actor,
                )
            advance_configuration_revision(configuration_state)
    except AuthOrgClientError as exc:
        return json_response({
            "ok": False,
            "error": str(exc),
            "message": "Auth 组织架构暂时不可用，请稍后重试",
        }, status=exc.status_code)
    except (TypeError, ValueError) as exc:
        return bad_request(str(exc))
    response_payload = bom_group_settings_payload(request)
    if current_org_revision is not None:
        response_payload["orgRevision"] = current_org_revision
    return json_response({"ok": True, **response_payload})


@csrf_exempt
def health(request):
    if request.method not in {"GET", "HEAD"}:
        return method_not_allowed()
    return json_response({
        "ok": True,
        "module": "product_archive",
    })


def json_not_found(request, exception=None):
    return bad_request("接口不存在", status=404)


@csrf_exempt
def product_archive_file_upload(request):
    if request.method != "POST":
        return method_not_allowed()
    try:
        content_length = int(request.META.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        content_length = 0
    if content_length > PRODUCT_ARCHIVE_VIDEO_MAX_SIZE + 1024 * 1024:
        return bad_request("文件不能超过40MB", status=413)
    kind = product_archive_upload_kind(request.POST.get("kind"))
    if not kind:
        return bad_request("文件类型不支持")
    max_size = PRODUCT_ARCHIVE_VIDEO_MAX_SIZE if kind == "product-video" else PRODUCT_ARCHIVE_FILE_MAX_SIZE
    if content_length > max_size + 1024 * 1024:
        return bad_request(f"文件不能超过{max_size // (1024 * 1024)}MB", status=413)
    if kind in PRODUCT_MATERIAL_FIELDS:
        product, denied = product_material_upload_access(request, request.POST.get("productId"), kind)
        if denied is not None:
            return denied
        sub_dir = f"product_materials/{kind}/{product.pk}"
        expected_kinds = None
        unsupported_message = "文件类型不支持"
    elif kind == "product-image":
        image_slot = normalize_product_image_slot(request.POST.get("slot") or "cover")
        if not image_slot:
            return bad_request("图片位置无效")
        field_key = product_image_field_key(image_slot)
        field_label = product_image_field_label(image_slot)
        permissions = effective_product_field_permissions(request)
        if not field_permission_is_editable(permissions, field_key):
            message = f"当前字段权限不允许上传{field_label}"
            return json_response({"ok": False, "error": message, "message": message}, status=403)
        sub_dir = "product_images"
        expected_kinds = {"image"}
        unsupported_message = "产品图片仅支持图片文件"
    elif kind == "product-video":
        permissions = effective_product_field_permissions(request)
        if not field_permission_is_editable(permissions, "introductionVideo"):
            return bad_request("当前字段权限不允许上传介绍视频", status=403)
        sub_dir = "product_videos"
        expected_kinds = {"video"}
        unsupported_message = "介绍视频仅支持MP4、WebM"
    else:
        denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        sub_dir = "certificate_attachments"
        expected_kinds = {"image", "pdf"}
        unsupported_message = "证书附件仅支持图片、PDF"

    uploads = request.FILES.getlist("files") or request.FILES.getlist("file")
    if len(uploads) > 1:
        return bad_request("每次只能上传一个文件")
    uploaded = (uploads or [None])[0]
    if uploaded is None:
        return bad_request("请选择要上传的文件")
    file_size = int(getattr(uploaded, "size", 0) or 0)
    if file_size > max_size:
        return bad_request(f"文件不能超过{max_size // (1024 * 1024)}MB", status=413)

    original_name = Path(str(uploaded.name or "附件")).name or "附件"
    uploaded_head = uploaded.read(256)
    uploaded.seek(0)
    detected_kind = uploaded_file_kind(header=uploaded_head)
    if expected_kinds is not None and detected_kind not in expected_kinds:
        return bad_request(unsupported_message)
    suffix, file_type = uploaded_file_metadata(uploaded_head)
    if kind == "product-video" and Path(original_name).suffix.lower() != suffix:
        return bad_request("视频文件扩展名与内容不一致")
    claimed_file_type = text(getattr(uploaded, "content_type", "")).lower()
    if kind in PRODUCT_MATERIAL_FIELDS:
        suffix = Path(original_name).suffix.lower()[:20]
        file_type = "application/octet-stream"
    if kind not in PRODUCT_MATERIAL_FIELDS and claimed_file_type and claimed_file_type not in {file_type, "application/octet-stream"}:
        return bad_request("文件内容与声明类型不一致")

    try:
        cleanup_orphaned_archive_files(older_than_seconds=24 * 60 * 60, limit=100)
    except OSError:
        pass

    today = timezone.localdate().strftime("%Y%m%d")
    safe_stem = safe_filename_part(Path(original_name).stem, "file")
    stored_name = f"{uuid.uuid4().hex}_{safe_stem}{suffix}"
    target_dir = product_archive_file_root() / sub_dir / today
    target_dir.mkdir(parents=True, exist_ok=True)
    output_path = target_dir / stored_name
    with output_path.open("wb") as target:
        for chunk in uploaded.chunks():
            target.write(chunk)

    relative_path = str(output_path.relative_to(product_archive_file_root())).replace(os.sep, "/")
    thumbnail_data = ""
    preview_data = ""
    if kind == "product-image":
        # Show a freshly uploaded image through a bounded server-rendered
        # variant even before the product itself has been saved.
        try:
            rendered = render_product_image_variant_bytes(
                product_archive_file_url(relative_path),
                image_slot,
                "thumbnail",
            )
            thumbnail_data = "data:image/jpeg;base64," + base64.b64encode(rendered).decode("ascii")
        except (OSError, ValueError):
            # Keep the upload usable for legacy/corrupt test fixtures; the
            # normal saved-product endpoint will report an unavailable image.
            thumbnail_data = ""
        try:
            rendered = render_product_image_variant_bytes(
                product_archive_file_url(relative_path),
                image_slot,
                "preview",
            )
            preview_data = "data:image/jpeg;base64," + base64.b64encode(rendered).decode("ascii")
        except (OSError, ValueError):
            preview_data = ""
    item = {
        "url": product_archive_file_url(relative_path),
        "path": f"{PRODUCT_ARCHIVE_FILE_DIR}/{relative_path}",
        "relativePath": relative_path,
        "fileName": original_name,
        "fileType": file_type,
        "size": file_size,
        "kind": detected_kind,
    }
    if thumbnail_data:
        item["thumbnailData"] = thumbnail_data
    if preview_data:
        item["previewData"] = preview_data
    return json_response({"ok": True, "item": item}, status=201)


@csrf_exempt
def product_archive_file_discard(request):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    kind = product_archive_upload_kind(payload.get("kind"))
    if kind in PRODUCT_MATERIAL_FIELDS:
        product, denied = product_material_upload_access(request, payload.get("productId"), kind)
        if denied is not None:
            return denied
        expected_prefix = f"product_materials/{kind}/{product.pk}/"
    elif kind == "product-image":
        image_slot = normalize_product_image_slot(payload.get("slot") or "cover")
        if not image_slot:
            return bad_request("图片位置无效")
        field_key = product_image_field_key(image_slot)
        field_label = product_image_field_label(image_slot)
        permissions = effective_product_field_permissions(request)
        if not field_permission_is_editable(permissions, field_key):
            return bad_request(f"当前字段权限不允许删除{field_label}", status=403)
        expected_prefix = "product_images/"
    elif kind == "product-video":
        permissions = effective_product_field_permissions(request)
        if not field_permission_is_editable(permissions, "introductionVideo"):
            return bad_request("当前字段权限不允许删除介绍视频", status=403)
        expected_prefix = "product_videos/"
    elif kind == "certificate-attachment":
        denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        expected_prefix = "certificate_attachments/"
    else:
        return bad_request("文件类型不支持")
    relative_path = local_file_relative_path(payload.get("url") or payload.get("relativePath"))
    if not relative_path or not relative_path.startswith(expected_prefix):
        return bad_request("文件路径无效")
    if relative_path in stored_archive_file_references():
        return bad_request("文件已被档案引用，不能删除", status=409)
    try:
        disk_path = Path(safe_join(product_archive_file_root(), relative_path))
    except SuspiciousFileOperation:
        return bad_request("文件路径无效")
    if disk_path.is_file():
        try:
            disk_path.unlink()
        except OSError:
            return bad_request("文件删除失败", status=500)
    return json_response({"ok": True, "relativePath": relative_path})


@xframe_options_sameorigin
def product_archive_file_download(request, relative_path):
    if request.method not in {"GET", "HEAD"}:
        return method_not_allowed()
    clean_path = str(relative_path or "").strip().lstrip("/")
    if not clean_path:
        return bad_request("文件不存在", status=404)
    if not signed_file_request_is_valid(clean_path, request.GET.get("token")):
        return bad_request("文件链接无效或已过期", status=403)
    if not product_archive_file_reference_access_allowed(request, clean_path):
        return bad_request("当前无权访问此文件", status=403)
    try:
        disk_path = resolve_product_archive_file_path(clean_path)
    except SuspiciousFileOperation:
        return bad_request("文件不存在", status=404)
    if not disk_path.exists() or not disk_path.is_file():
        return bad_request("文件不存在", status=404)
    if clean_path.startswith("product_materials/"):
        product, field_key = product_material_owner(clean_path)
        if product is None:
            return bad_request("当前无权访问此文件", status=403)
        filename = next((entry.get("fileName") for entry in (product.payload or {}).get(field_key, [])
                         if isinstance(entry, dict) and local_file_relative_path(entry.get("url")) == clean_path), disk_path.name)
        response = FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename,
                                content_type="application/octet-stream")
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return response
    return product_archive_file_response(disk_path, Path(clean_path).name or disk_path.name, request)


@csrf_exempt
def bootstrap(request):
    if request.method != "GET":
        return method_not_allowed()
    initial = truthy_query_param(request.GET.get("initial") or request.GET.get("lite"))
    return json_response(bootstrap_payload(request, initial=initial))


@csrf_exempt
def replace_all(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请改用单项保存接口", status=413)
        return bad_request("请求数据格式错误")
    required_collections = ("products", "parameters", "certificates", "categories")
    invalid_collections = [key for key in required_collections if not isinstance(payload.get(key), list)]
    if invalid_collections:
        return bad_request(f"全量覆盖缺少有效数组：{', '.join(invalid_collections)}")
    invalid_rows = [
        f"{key}[{index}]"
        for key in required_collections
        for index, item in enumerate(payload[key])
        if not isinstance(item, dict)
    ]
    if invalid_rows:
        return bad_request(f"全量覆盖数组元素必须是对象：{', '.join(invalid_rows[:5])}")

    product_rows = payload["products"]
    parameter_rows = payload["parameters"]
    certificate_rows = payload["certificates"]
    before_file_state = {
        "products": list(ProductArchiveProduct.objects.filter(deleted_at__isnull=True).values_list("payload", flat=True)),
        "certificates": [
            {"payload": item_payload, "previewUrl": preview_url}
            for item_payload, preview_url in ProductArchiveCertificate.objects.filter(
                deleted_at__isnull=True,
            ).values_list("payload", "preview_url")
        ],
    }
    try:
        next_categories = validate_category_tree_items(payload.get("categories"))
        if product_rows and not next_categories:
            raise ValueError("存在产品时至少需要保留一个产品域")
        for product_payload in product_rows:
            validate_product_category_path(product_payload, next_categories, require_domain=True)
        product_ids = [
            product_id_int(item.get("id"), required=True)
            for item in product_rows
            if text(item.get("id"))
        ]
        parameter_codes = [bounded_text(item.get("id"), 128, "参数编号", required=True) for item in parameter_rows]
        certificate_codes = [bounded_text(item.get("id"), 128, "证书编号", required=True) for item in certificate_rows]
        for label, codes in (
            ("产品数据库ID", product_ids),
            ("参数编号", parameter_codes),
            ("证书编号", certificate_codes),
        ):
            if len(codes) != len(set(codes)):
                raise ValueError(f"{label}在全量数据中重复")

        with transaction.atomic():
            category_state, conflict = lock_configuration_revision(
                {"revision": payload.get("categoryRevision")},
                PRODUCT_CATEGORY_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            permission_state = lock_configuration_state(PRODUCT_PERMISSION_CONFIGURATION_KEY)
            previous_categories = current_category_tree_items()
            validate_category_client_depth(previous_categories, next_categories, payload.get("categoryMaxDepth"))
            ensure_relational_category_records(previous_categories)
            list(ProductArchiveParameter.objects.select_for_update().order_by("code"))
            locked_products = list(ProductArchiveProduct.objects.select_for_update().order_by("pk"))
            previous_product_payloads = {
                product.pk: unfiltered_product_payload(product)
                for product in locked_products
            }
            backfill_product_category_nodes(locked_products)
            saved_categories = synchronize_category_records(next_categories)
            synchronize_product_category_caches(locked_products)

            # Resolve product relation keys before processing parameters and
            # certificates. Unknown client IDs are never persisted as keys.
            product_id_map = {}
            saved_product_ids = []
            saved_product_rows = []
            for raw_product in product_rows:
                requested_id = product_id_int(raw_product.get("id")) if text(raw_product.get("id")) else None
                if requested_id is not None and not ProductArchiveProduct.objects.filter(pk=requested_id).exists():
                    raise ValueError(f"产品数据库ID不存在：{requested_id}")
                saved_product = upsert_product(
                    raw_product,
                    product_pk=requested_id,
                    auto_generate=True,
                    defer_optional_groups=True,
                )
                if requested_id is not None:
                    record_product_bom_price_change(
                        request,
                        saved_product,
                        previous_product_payloads.get(requested_id, {}),
                        unfiltered_product_payload(saved_product),
                    )
                saved_product_rows.append((raw_product, saved_product))
                saved_product_ids.append(saved_product.pk)
                if requested_id is not None:
                    product_id_map[str(requested_id)] = str(saved_product.pk)

            # Product references can point at another row in the same full
            # replacement request. Apply grouped options only after every
            # product has been materialized so all database IDs are resolvable.
            for raw_product, saved_product in saved_product_rows:
                if (
                    optional_groups_supplied(raw_product)
                    or "optionalProductIds" in raw_product
                    or "optionalProducts" in raw_product
                ):
                    apply_product_optional_groups(saved_product, raw_product)

            def remap_product_reference(value):
                reference = text(value)
                if not reference:
                    return ""
                normalized = product_id_map.get(reference) or product_id_text(reference)
                if not normalized:
                    raise ValueError(f"产品关联必须使用数据库ID：{reference}")
                if not ProductArchiveProduct.objects.filter(pk=product_id_int(normalized)).exists():
                    raise ValueError(f"关联产品不存在：{reference}")
                return normalized

            def remap_product_references(raw_item):
                result = dict(raw_item)
                for key in ("productId", "ownerProductId", "product_id", "owner_product_id"):
                    if key in result:
                        result[key] = remap_product_reference(result.get(key))
                for key in ("productIds", "product_ids"):
                    if key in result:
                        result[key] = unique_text_list([
                            remap_product_reference(value)
                            for value in list_value(result.get(key))
                        ])
                return result

            parameter_rows = [
                remap_product_references(item)
                for item in parameter_rows
            ]
            certificate_rows = [
                remap_product_references(item)
                for item in certificate_rows
            ]
            product_parameter_rows = [
            item for item in parameter_rows
            if text(item.get("parameterStorage")) == "product"
            or bool(text(item.get("productId")))
            or bool(text(item.get("sourceParameterId")))
            or not parameter_payload_is_shared(item)
            ]
            shared_parameter_rows = [item for item in parameter_rows if item not in product_parameter_rows]
            shared_parameter_codes = [text(item.get("id")) for item in shared_parameter_rows]
            explicit_pairs = {
                (text(item.get("sourceParameterId")), text(item.get("productId") or (unique_text_list(item.get("productIds")) or [""])[0]))
                for item in product_parameter_rows
                if text(item.get("sourceParameterId"))
            }
            if len(explicit_pairs) != len([item for item in product_parameter_rows if text(item.get("sourceParameterId"))]):
                raise ValueError("同一产品不能重复绑定同一个共有参数")

            removed_parameter_ids = list(ProductArchiveProductParameter.objects.filter(
                deleted_at__isnull=True,
            ).values_list("code", flat=True))
            remove_parameter_ids_from_product_orders(removed_parameter_ids)
            ProductArchiveProductParameter.objects.filter(deleted_at__isnull=True).delete()
            ProductArchiveCertificate.objects.filter(deleted_at__isnull=True).delete()
            now = timezone.now()
            ProductArchiveProduct.objects.filter(deleted_at__isnull=True).exclude(
                pk__in=saved_product_ids,
            ).update(deleted_at=now, updated_at=now)
            ProductArchiveParameter.objects.filter(deleted_at__isnull=True).exclude(
                code__in=shared_parameter_codes,
            ).update(deleted_at=now, updated_at=now)

            for item in shared_parameter_rows:
                if ProductArchiveProductParameter.objects.filter(code=text(item.get("id"))).exists():
                    raise ValueError("参数编号在共有参数和产品参数之间重复")
                shared = upsert_parameter(item)
                for product_id in unique_text_list(item.get("productIds")):
                    if (shared.code, product_id) in explicit_pairs:
                        continue
                    existing_copy = ProductArchiveProductParameter.objects.filter(
                        source_parameter_id=shared.code,
                        product_id=product_id,
                    ).first()
                    copy_payload = {
                        **item,
                        "id": existing_copy.code if existing_copy is not None else product_parameter_copy_code(shared.code, product_id),
                        "sourceParameterId": shared.code,
                        "productId": product_id,
                        "productIds": [product_id],
                        "parameterStorage": "product",
                    }
                    upsert_product_parameter(copy_payload)
            for item in product_parameter_rows:
                source_code = text(item.get("sourceParameterId"))
                product_id = text(item.get("productId") or (unique_text_list(item.get("productIds")) or [""])[0])
                existing_copy = None
                if source_code and product_id:
                    existing_copy = ProductArchiveProductParameter.objects.filter(
                        source_parameter_id=source_code,
                        product_id=product_id,
                    ).first()
                requested_code = text(item.get("id"))
                if ProductArchiveParameter.objects.filter(code=requested_code).exists():
                    raise ValueError("参数编号在共有参数和产品参数之间重复")
                if existing_copy is not None and existing_copy.code != requested_code:
                    if ProductArchiveParameter.objects.filter(code=requested_code).exists() or ProductArchiveProductParameter.objects.filter(
                        code=requested_code,
                    ).exclude(pk=existing_copy.pk).exists():
                        raise ValueError("参数编号或产品绑定已存在")
                    old_code = existing_copy.code
                    existing_copy.code = requested_code
                    existing_copy.payload = {**(existing_copy.payload or {}), "id": requested_code}
                    existing_copy.save(update_fields=["code", "payload", "updated_at"])
                    replace_parameter_id_in_product_orders(old_code, requested_code)
                    remap_history_target("parameter", old_code, requested_code)
                upsert_product_parameter(item)
            for item in certificate_rows:
                upsert_certificate(item)
            domain_renames = category_domain_renames(previous_categories, saved_categories)
            synchronize_domain_field_permissions(previous_categories, saved_categories, domain_renames)
            advance_configuration_revision(category_state)
            advance_configuration_revision(permission_state)
            refresh_product_parameter_previews_for_product_ids(ProductArchiveProduct.objects.values_list("pk", flat=True))
    except ProductCategoryConflictError as exc:
        return bad_request(str(exc), status=409)
    except (IntegrityError, ValueError) as exc:
        return bad_request(str(exc))
    cleanup_replaced_archive_files(before_file_state, {})
    invalidate_request_product_permission_context(request)
    return json_response(bootstrap_payload(request))


def comma_separated_values(value):
    return unique_text_list(str(value or "").split(","))


def filter_product_collection_queryset(request, queryset):
    from .domains import BY_SLUG
    from .domains.context import current_domain

    keyword = text(request.GET.get("q"))
    if keyword:
        queryset = queryset.filter(
            product_kingdee_code_search_q(keyword)
            | Q(name__icontains=keyword)
            | Q(short_name__icontains=keyword)
            | Q(model__icontains=keyword)
            | Q(brand__icontains=keyword)
        )
    name_keyword = text(request.GET.get("name"))
    parameter_keyword = text(request.GET.get("parameter"))
    include_short_name = request.GET.get("includeShortName") != "0"
    slug = current_domain()
    domain = BY_SLUG[slug][0] if slug else product_category_text(request.GET.get("productDomain"))
    permissions = None
    if domain and ((name_keyword and include_short_name) or parameter_keyword):
        permissions = effective_product_field_permissions(request, domain)
    if name_keyword:
        name_match = Q(name__icontains=name_keyword)
        if include_short_name and (permissions is None or field_permission_is_visible(permissions, "shortName")):
            name_match |= Q(short_name__icontains=name_keyword)
        queryset = queryset.filter(name_match)
    model_keyword = text(request.GET.get("model"))
    if model_keyword:
        queryset = queryset.filter(model__icontains=model_keyword)
    code_keyword = text(request.GET.get("code"))
    if code_keyword:
        queryset = queryset.filter(product_kingdee_code_search_q(code_keyword))
    for query_key, field_name in (
        ("productDomain", "product_domain"),
        ("levelTwo", "level_two"),
        ("category", "category"),
        ("levelFour", "level_four"),
    ):
        value = text(request.GET.get(query_key))
        if value:
            queryset = queryset.filter(**{field_name: value})
    lifecycle_values = comma_separated_values(request.GET.get("lifecycle"))
    if lifecycle_values:
        queryset = queryset.filter(lifecycle__in=lifecycle_values)
    if parameter_keyword:
        if permissions is not None and not field_permission_is_visible(permissions, "parameterInfo"):
            return queryset.none()
        parameter_fields = ("scheme", "tender", "bid")
        if "parameterFields" in request.GET:
            selected = set(comma_separated_values(request.GET.get("parameterFields")))
            parameter_fields = [field for field in parameter_fields if field in selected]
            if not parameter_fields:
                return queryset.none()
        else:
            parameter_fields += ("note",)
        parameter_match = Q()
        for field in parameter_fields:
            parameter_match |= Q(**{f"archive_parameters__{field}__icontains": parameter_keyword})
        queryset = queryset.filter(parameter_match, archive_parameters__deleted_at__isnull=True)
    return queryset.distinct()


def product_export_selected_fields(request):
    requested_keys = comma_separated_values(request.GET.get("fields"))
    if not requested_keys:
        raise ValueError("请至少选择一个导出字段")
    if len(requested_keys) > PRODUCT_EXPORT_MAX_FIELDS:
        raise ValueError(f"一次最多导出{PRODUCT_EXPORT_MAX_FIELDS}个字段")
    definitions = {field["key"]: field for field in product_export_field_definitions()}
    unknown_keys = [key for key in requested_keys if key not in definitions]
    if unknown_keys:
        raise ValueError(f"存在不可导出的字段：{'、'.join(unknown_keys[:5])}")
    return [definitions[key] for key in requested_keys]


def product_export_field_value(data, field):
    key = field["key"]
    value = nested_get(data, key)
    if key == "imageData":
        image_values = [
            data.get("imageData"),
            *list_value(data.get("detailImages")),
            *list_value(data.get("otherImages")),
        ]
        return "\n".join(unique_text_list(image_values))
    if key == "optionalProducts":
        lines = []
        for group in list_value(data.get("optionalGroups")):
            if not isinstance(group, dict):
                continue
            group_name = text(group.get("name")) or "选配件"
            mode = "单选" if text(group.get("selectionType")) == "single" else "多选"
            required = "必选" if bool(group.get("required")) else "选填"
            options = []
            for option in list_value(group.get("items")):
                if not isinstance(option, dict):
                    continue
                name = text(option.get("shortName") or option.get("name")) or "产品"
                model = text(option.get("model"))
                quantity = text(option.get("quantity")) or "1"
                label = f"{name} {model}".strip()
                options.append(f"{label} x {quantity}")
            lines.append(f"{group_name}（{mode}，{required}）：{'；'.join(options) or '-'}")
        return "\n".join(lines)
    if field.get("type") == "dimensions" and isinstance(value, dict):
        dimensions = " x ".join(
            text(value.get(part)) or "-"
            for part in ("length", "width", "height")
        )
        volume = text(value.get("volumeM3"))
        return f"{dimensions} cm" + (f"\n体积：{volume} m³" if volume else "")
    if field.get("type") == "boolean":
        return "是" if bool(value) else "否"
    if field.get("type") == "number" and value not in (None, "") and not isinstance(value, bool):
        try:
            number = Decimal(text(value).replace(",", "").replace("，", ""))
        except (InvalidOperation, TypeError, ValueError):
            pass
        else:
            if number.is_finite():
                return int(number) if number == number.to_integral_value() else float(number)
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return "" if value is None else value


def excel_safe_cell_value(value):
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    raw = str(value or "").replace("\x00", "")
    if raw.startswith(("=", "+", "-", "@")):
        raw = f"'{raw}"
    return raw[:32767]


def product_export_xlsx(product_rows, selected_fields, request):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    include_optional_products = any(field["key"] == "optionalProducts" for field in selected_fields)
    optional_groups = (
        optional_group_payloads_for_items(product_rows, request=request)
        if include_optional_products
        else {}
    )
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "产品档案"
    worksheet.freeze_panes = "A2"
    worksheet.sheet_view.showGridLines = True
    worksheet.append([field["label"] for field in selected_fields])

    header_fill = PatternFill(fill_type="solid", fgColor="2563EB")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in worksheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    worksheet.row_dimensions[1].height = 26

    max_widths = [len(str(field["label"])) * 2 for field in selected_fields]
    for item in product_rows:
        data = product_to_dict(
            item,
            field_permissions=None,
            include_optional_products=include_optional_products,
            request=request,
            commodity_payload={},
            optional_groups=optional_groups.get(item.pk, []),
        )
        values = [
            excel_safe_cell_value(product_export_field_value(data, field))
            for field in selected_fields
        ]
        worksheet.append(values)
        row_index = worksheet.max_row
        for column_index, value in enumerate(values, start=1):
            cell = worksheet.cell(row=row_index, column=column_index)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            text_width = max((len(part) for part in str(value).splitlines()), default=0)
            max_widths[column_index - 1] = max(max_widths[column_index - 1], min(text_width * 1.15, 48))

    final_column = get_column_letter(len(selected_fields))
    worksheet.auto_filter.ref = f"A1:{final_column}{max(1, worksheet.max_row)}"
    for index, width in enumerate(max_widths, start=1):
        worksheet.column_dimensions[get_column_letter(index)].width = max(12, min(width + 2, 50))

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


@csrf_exempt
def products_export(request):
    if request.method != "GET":
        return method_not_allowed()
    try:
        selected_fields = product_export_selected_fields(request)
    except ValueError as exc:
        return bad_request(str(exc))

    queryset = filter_product_collection_queryset(
        request,
        archive_queryset(ProductArchiveProduct, request),
    )
    category_items = current_category_tree_items()
    product_rows = list(product_listing_ordered_queryset(queryset, category_items))
    domain_permissions = {}
    for item in product_rows:
        product_domain = product_category_text(item.product_domain)
        permissions = domain_permissions.setdefault(
            product_domain,
            effective_product_field_permissions(request, product_domain),
        )
        denied_field = next((
            field
            for field in selected_fields
            if not field_permission_is_visible(permissions, field["permissionKey"])
        ), None)
        if denied_field is not None:
            return bad_request(
                f"当前无“{denied_field['label']}”字段查看权限，请重新选择导出字段",
                status=403,
            )

    try:
        content = product_export_xlsx(product_rows, selected_fields, request)
    except (OSError, ValueError) as exc:
        return bad_request(str(exc) or "产品档案导出失败", status=409)
    domain_name = safe_filename_part(request.GET.get("productDomain"), "全部产品")
    timestamp = timezone.localtime(timezone.now()).strftime("%Y%m%d_%H%M%S")
    filename = f"产品档案_{domain_name}_{timestamp}.xlsx"
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f"attachment; filename=product-archive.xlsx; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Product-Count"] = str(len(product_rows))
    response["X-Product-Field-Count"] = str(len(selected_fields))
    return response


def filter_parameter_collection_queryset(request, queryset, managed_domains=None):
    product_scope = Q(
        product_copies__deleted_at__isnull=True,
        product_copies__product__deleted_at__isnull=True,
    )
    if managed_domains is not None:
        product_scope &= Q(product_copies__product__product_domain__in=managed_domains)

    keyword = text(request.GET.get("q"))
    if keyword:
        queryset = queryset.filter(
            Q(code__icontains=keyword)
            | Q(bid__icontains=keyword)
            | Q(tender__icontains=keyword)
            | Q(scheme__icontains=keyword)
            | Q(tag__icontains=keyword)
            | Q(note__icontains=keyword)
            | (
                product_scope
                & (
                    product_kingdee_code_search_q(keyword, "product_copies__product")
                    | Q(product_copies__product__name__icontains=keyword)
                    | Q(product_copies__product__short_name__icontains=keyword)
                    | Q(product_copies__product__model__icontains=keyword)
                )
            )
        )
    for query_key, field_name in (
        ("bid", "bid"),
        ("tender", "tender"),
        ("scheme", "scheme"),
        ("note", "note"),
    ):
        value = text(request.GET.get(query_key))
        if value:
            queryset = queryset.filter(**{f"{field_name}__icontains": value})
    for tag in comma_separated_values(request.GET.get("tags")):
        queryset = queryset.filter(Q(tag=tag) | Q(payload__tags__contains=[tag]))

    product_keyword = text(request.GET.get("product"))
    product_domain = text(request.GET.get("productDomain"))
    level_two = text(request.GET.get("levelTwo"))
    category = text(request.GET.get("category"))
    level_four = text(request.GET.get("levelFour"))
    if product_keyword or product_domain or level_two or category or level_four:
        relation_filter = product_scope
        if product_keyword:
            relation_filter &= (
                product_kingdee_code_search_q(product_keyword, "product_copies__product")
                | Q(product_copies__product__name__icontains=product_keyword)
                | Q(product_copies__product__short_name__icontains=product_keyword)
                | Q(product_copies__product__model__icontains=product_keyword)
            )
        if product_domain:
            relation_filter &= Q(product_copies__product__product_domain=product_domain)
        if level_two:
            relation_filter &= Q(product_copies__product__level_two=level_two)
        if category:
            relation_filter &= Q(product_copies__product__category=category)
        if level_four:
            relation_filter &= Q(product_copies__product__level_four=level_four)
        queryset = queryset.filter(relation_filter)
    return queryset.distinct()


@csrf_exempt
def product_thumbnails(request):
    if request.method != "GET":
        return method_not_allowed()

    raw_ids = [value.strip() for value in text(request.GET.get("ids")).split(",") if value.strip()]
    if len(raw_ids) > PRODUCT_THUMBNAIL_BATCH_LIMIT:
        return bad_request(f"每次最多读取{PRODUCT_THUMBNAIL_BATCH_LIMIT}张产品缩略图")
    if any(not product_id_text(value) for value in raw_ids):
        return bad_request("产品ID必须是正整数")
    product_ids = product_id_ints(raw_ids)
    if not product_ids:
        response = json_response({"ok": True, "items": []})
        response["Cache-Control"] = "private, no-store"
        return response

    queryset = archive_queryset(ProductArchiveProduct, request).filter(pk__in=product_ids)
    products_by_id = {item.pk: item for item in queryset}
    permission_cache = {}
    rows = []
    image_rows = []
    for product_id in product_ids:
        item = products_by_id.get(product_id)
        if item is None:
            continue
        permissions = product_field_permissions_for_item(request, item, cache=permission_cache)
        image_visible = field_permission_is_visible(permissions, "imageData")
        rows.append((item, image_visible))
        if image_visible and product_image_slot_url(item, "cover"):
            image_rows.append(item)

    # Product saves normally prepare this compact 128px derivative. The batch
    # path also repairs older imported rows once, then serves them from disk.
    ensure_product_thumbnails(image_rows)
    items = []
    for item, image_visible in rows:
        payload = item.payload if isinstance(item.payload, dict) else {}
        items.append({
            "id": item.pk,
            "imageThumb": product_thumb_data_url(item) if image_visible else "",
            "imageTone": payload.get("imageTone") or "#dbeafe",
        })
    response = json_response({"ok": True, "items": items})
    response["Cache-Control"] = "private, no-store"
    return response


@csrf_exempt
def products(request):
    if request.method == "GET":
        field_permissions = effective_product_field_permissions(request)
        permission_overrides = None
        if truthy_query_param(request.GET.get("forCommodityManagement")):
            # The commodity editor is allowed to maintain the per-product
            # attribute even when that field is hidden in the standalone
            # product detail view. Do not broaden ordinary product responses.
            from .commodity_views import _commodity_edit_allowed

            if _commodity_edit_allowed(request):
                permission_overrides = {"productAttribute": PRODUCT_FIELD_PERMISSION_EDIT}
        queryset = archive_queryset(ProductArchiveProduct, request)
        queryset = filter_product_collection_queryset(request, queryset)
        category_items = current_category_tree_items()
        include_bom_price_changes = truthy_query_param(request.GET.get("includeBomPriceChanges"))
        include_optional_groups = truthy_query_param(request.GET.get("includeOptionalGroups"))
        only_unread_bom_price_changes = truthy_query_param(request.GET.get("onlyUnreadBomPriceChanges"))
        if only_unread_bom_price_changes:
            if not include_bom_price_changes:
                return bad_request("只看未阅必须同时请求BOM价格变动信息")
            denied = require_product_archive_module_visible(request, "priceInfo.bomPrice", "BOM价格查看")
            if denied is not None:
                return denied
            queryset = filter_product_queryset_by_visible_field(
                queryset,
                request,
                "priceInfo.bomPrice",
            )
            queryset = filter_unread_bom_price_change_products(queryset, request_user_id(request))
        if pagination_requested(request):
            try:
                result = paginated_product_queryset_payload(
                    request,
                    queryset,
                    lambda rows: product_list_to_dicts(
                        rows,
                        field_permissions=field_permissions,
                        request=request,
                        ensure_thumbnails=False,
                        embed_thumbnails=False,
                        permission_overrides=permission_overrides,
                        include_bom_price_changes=include_bom_price_changes,
                        include_optional_groups=include_optional_groups,
                    ),
                    category_items,
                )
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        product_rows = sort_product_rows_for_listing(queryset, category_items)
        return json_response({
            "ok": True,
            "items": product_list_to_dicts(
                product_rows,
                field_permissions=field_permissions,
                request=request,
                permission_overrides=permission_overrides,
                include_bom_price_changes=include_bom_price_changes,
                include_optional_groups=include_optional_groups,
            ),
        })
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        if any(key in payload and payload.get(key) not in (None, "", {}, []) for key in ("commodityId", "commodityProductId")):
            return bad_request("商品归属请在商品管理中调整")
        category_items = current_category_tree_items()
        target_product_domain, _, _, _ = validate_product_category_path(
            payload,
            category_items,
            require_domain=True,
        )
        denied = require_product_create_delete_permission(request, "新增", target_product_domain)
        if denied is not None:
            return denied
        payload = preserve_non_editable_product_fields(None, payload, effective_product_field_permissions(request, target_product_domain))
        denied = require_product_managed_domain_access(request, payload=payload)
        if denied is not None:
            return denied
        denied = require_related_product_domain_access(request, optional_product_ids_from_payload(payload))
        if denied is not None:
            return denied
        with transaction.atomic():
            item = upsert_product(payload, auto_generate=True)
            refresh_product_parameter_preview(item)
            history_item = record_archive_mutation(
                request,
                "product",
                item,
                "新增产品档案",
                after=unfiltered_product_payload(item),
            )
    except IntegrityError:
        return bad_request("金蝶代码已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc), status=409 if "已存在" in str(exc) else 400)
    ensure_product_thumbnail(item)
    invalidate_request_product_permission_context(request)
    return json_response({
        "ok": True,
        "item": product_to_dict(
            item,
            field_permissions=product_field_permissions_for_item(request, item),
            include_optional_products=True,
            request=request,
        ),
        "historyItem": history_to_dict(history_item, request),
    }, status=201)


@csrf_exempt
def product_detail(request, pk):
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_product_managed_domain_access(request, item=item)
    if denied is not None:
        return denied
    if request.method == "GET":
        permissions = product_field_permissions_for_item(request, item)
        detail = product_detail_to_dict(
            item,
            field_permissions=permissions,
            request=request,
            include_bom=request.GET.get("includeBom") != "0",
        )
        if permissions is None or field_permission_is_visible(permissions, "certificateInfo"):
            certificates = [
                certificate
                for certificate in ProductArchiveCertificate.objects.filter(
                    deleted_at__isnull=True,
                ).prefetch_related("product_bindings").order_by("id")
                if str(item.pk) in certificate_product_id_list(certificate)
                or text(certificate.owner_product_id) == str(item.pk)
            ]
            detail["related"] = {
                "certificates": [certificate_to_dict(certificate) for certificate in certificates],
            }
        return json_response({"ok": True, "item": detail})
    if request.method == "POST":
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if payload.get("restore") is not True:
            return method_not_allowed()
        if item.deleted_at is None:
            return bad_request("产品不在回收站中", status=409)
        denied = require_product_create_delete_permission(request, "恢复", item.product_domain)
        if denied is not None:
            return denied
        with transaction.atomic():
            # Match category mutations' lock order so a category cannot be
            # deleted between restore validation and reactivating the product.
            lock_configuration_state(PRODUCT_CATEGORY_CONFIGURATION_KEY)
            lock_configuration_state(PRODUCT_PERMISSION_CONFIGURATION_KEY)
            invalidate_request_product_permission_context(request)
            item = ProductArchiveProduct.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is None:
                return bad_request("产品不在回收站中", status=409)
            denied = require_product_managed_domain_access(request, item=item)
            if denied is not None:
                return denied
            denied = require_product_create_delete_permission(request, "恢复", item.product_domain)
            if denied is not None:
                return denied
            category_node, denied = resolve_product_restore_category(request, item, payload)
            if denied is not None:
                return denied
            category_before = product_category_history_payload(item) if "categoryPath" in payload else None
            snapshot = (item.payload or {}).get(PRODUCT_DELETE_LINK_SNAPSHOT_KEY)
            snapshot = snapshot if isinstance(snapshot, dict) else {}
            parameter_codes = sorted({
                text(row.get("id"))
                for row in list_value(snapshot.get("parameters"))
                if isinstance(row, dict) and text(row.get("id"))
            })
            certificate_codes = sorted({
                text(row.get("id"))
                for row in list_value(snapshot.get("certificates"))
                if isinstance(row, dict) and text(row.get("id"))
            })
            parameters_by_code = {
                parameter.code: parameter
                for parameter in ProductArchiveProductParameter.objects.select_for_update().filter(
                    code__in=parameter_codes,
                ).order_by("code")
            }
            certificates_by_code = {
                certificate.code: certificate
                for certificate in ProductArchiveCertificate.objects.select_for_update().filter(
                    code__in=certificate_codes,
                ).order_by("code")
            }
            if category_before is not None:
                apply_category_path_to_product(item, category_record_path(category_node), category_node)
            elif item.category_node_id != category_node.pk:
                item.category_node = category_node
                item.save(update_fields=["category_node"])
            history_item, updated_parameters, updated_certificates = restore_product_archive_item(
                request,
                item,
                parameters_by_code,
                certificates_by_code,
                category_before=category_before,
            )
        ensure_product_thumbnail(item)
        field_permissions = product_field_permissions_for_item(request, item)
        return json_response({
            "ok": True,
            "item": product_to_dict(
                item,
                field_permissions=field_permissions,
                include_optional_products=True,
                request=request,
            ),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, updated_parameters, updated_certificates),
        })
    if request.method in {"PUT", "PATCH"}:
        if item.deleted_at is not None:
            return bad_request("请先通过恢复操作还原产品", status=409)
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        request_payload = dict(payload)
        try:
            bom_price_change_note = normalized_bom_price_change_note(
                request_payload.pop("bomPriceChangeNote", None)
            )
        except ValueError as exc:
            return bad_request(str(exc))
        payload.pop("bomPriceChangeNote", None)
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        field_permissions = effective_product_field_permissions(request, item.product_domain)
        if not product_permission_has_editable_product_field(field_permissions):
            return bad_request("当前无可编辑产品字段", status=403)
        supplied_id_value = payload.get("id")
        supplied_id = product_id_text(supplied_id_value)
        if text(supplied_id_value) and supplied_id != str(item.pk):
            return bad_request("产品数据库ID不可修改")
        if request.method == "PATCH":
            payload = merge_patch_payload(unfiltered_product_payload(item), payload)
        if not field_permission_is_editable(field_permissions, "commodityInfo"):
            for commodity_key in ("commodity", "commodityId", "commodityProductId", "commodityFields", "commodityValues"):
                payload.pop(commodity_key, None)
                request_payload.pop(commodity_key, None)
        payload = preserve_non_editable_product_fields(item, payload, field_permissions)
        try:
            validate_product_category_path(payload, current_category_tree_items(), require_domain=True)
        except ValueError as exc:
            return bad_request(str(exc))
        denied = require_product_managed_domain_access(request, payload=payload)
        if denied is not None:
            return denied
        try:
            optional_product_ids = optional_product_ids_from_payload(payload, owner_id=str(item.pk))
        except ValueError as exc:
            return bad_request(str(exc))
        denied = require_related_product_domain_access(request, optional_product_ids)
        if denied is not None:
            return denied
        target_product_domain = product_domain_from_payload(payload)
        if target_product_domain != product_category_text(item.product_domain):
            denied = require_product_category_edit_target(request, target_product_domain)
            if denied is not None:
                return denied
        before_payload = unfiltered_product_payload(item)
        try:
            with transaction.atomic():
                item = ProductArchiveProduct.objects.select_for_update().filter(pk=item.pk).first()
                if item is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                conflict = revision_conflict_response(payload, item)
                if conflict is not None:
                    return conflict
                if item.deleted_at is not None:
                    return bad_request("请先通过恢复操作还原产品", status=409)
                field_permissions = effective_product_field_permissions(request, item.product_domain)
                if not product_permission_has_editable_product_field(field_permissions):
                    return bad_request("当前无可编辑产品字段", status=403)
                payload = (
                    merge_patch_payload(unfiltered_product_payload(item), request_payload)
                    if request.method == "PATCH"
                    else dict(request_payload)
                )
                supplied_id_value = payload.get("id")
                supplied_id = product_id_text(supplied_id_value)
                if text(supplied_id_value) and supplied_id != str(item.pk):
                    return bad_request("产品数据库ID不可修改")
                payload = preserve_non_editable_product_fields(item, payload, field_permissions)
                if not field_permission_is_editable(field_permissions, "commodityInfo"):
                    for commodity_key in ("commodity", "commodityId", "commodityProductId", "commodityFields", "commodityValues"):
                        payload.pop(commodity_key, None)
                        request_payload.pop(commodity_key, None)
                else:
                    validate_product_commodity_change(item, payload)
                validate_product_category_path(payload, current_category_tree_items(), require_domain=True)
                denied = require_product_managed_domain_access(request, payload=payload)
                if denied is not None:
                    return denied
                denied = require_related_product_domain_access(
                    request,
                    optional_product_ids_from_payload(payload, owner_id=str(item.pk)),
                )
                if denied is not None:
                    return denied
                target_product_domain = product_domain_from_payload(payload)
                if target_product_domain != product_category_text(item.product_domain):
                    denied = require_product_category_edit_target(request, target_product_domain)
                    if denied is not None:
                        return denied
                before_payload = unfiltered_product_payload(item)
                saved = upsert_product(payload, product_pk=item.pk)
                apply_product_commodity_values(saved, payload)
                refresh_product_parameter_preview(saved)
                record_product_bom_price_change(
                    request,
                    saved,
                    before_payload,
                    unfiltered_product_payload(saved),
                    change_note=bom_price_change_note,
                )
                history_item = record_archive_mutation(
                    request,
                    "product",
                    saved,
                    "编辑产品档案",
                    before=before_payload,
                    after=unfiltered_product_payload(saved),
                )
        except IntegrityError:
            return bad_request("金蝶代码已存在，请更换", status=409)
        except (ValueError, CommodityValidationError) as exc:
            return bad_request(str(exc))
        ensure_product_thumbnail(saved)
        cleanup_replaced_archive_files(before_payload, unfiltered_product_payload(saved))
        cleanup_stale_product_thumbnails(saved)
        cleanup_stale_product_image_variants(saved)
        return json_response({
            "ok": True,
            "item": product_to_dict(
                saved,
                field_permissions=product_field_permissions_for_item(request, saved, field_permissions),
                include_optional_products=True,
                request=request,
            ),
            "historyItem": history_to_dict(history_item, request),
        })
    if request.method == "DELETE":
        if item.deleted_at is not None:
            return bad_request("产品已在回收站中", status=409)
        denied = require_product_create_delete_permission(request, "删除", item.product_domain)
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        with transaction.atomic():
            item = ProductArchiveProduct.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is not None:
                return bad_request("产品已在回收站中", status=409)
            parameter_pks = [
                parameter.pk
                for parameter in ProductArchiveProductParameter.objects.all()
                if str(item.pk) in parameter_product_id_list(parameter)
            ]
            parameter_rows = list(ProductArchiveProductParameter.objects.select_for_update().filter(
                pk__in=parameter_pks,
            ).order_by("code"))
            certificate_codes = {
                certificate.code
                for certificate in ProductArchiveCertificate.objects.all()
                if str(item.pk) in certificate_product_id_list(certificate)
            }
            certificate_rows = list(ProductArchiveCertificate.objects.select_for_update().filter(
                code__in=certificate_codes,
            ).order_by("code"))
            history_item, updated_parameters, updated_certificates = soft_delete_product_archive_item(
                request,
                item,
                parameter_rows,
                certificate_rows,
            )
        ensure_product_thumbnail(item)
        return json_response({
            "ok": True,
            "item": product_to_dict(item, field_permissions=product_field_permissions_for_item(request, item)),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, updated_parameters, updated_certificates),
        })
    return method_not_allowed()


def require_bom_price_history_access(request, item):
    denied = require_product_managed_domain_access(request, item=item)
    if denied is not None:
        return denied
    permissions = product_field_permissions_for_item(request, item)
    if field_permission_is_visible(permissions, "priceInfo.bomPrice"):
        return None
    message = "当前无BOM价格查看权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


@csrf_exempt
def product_bom_price_history(request, pk):
    if request.method != "GET":
        return method_not_allowed()
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_bom_price_history_access(request, item)
    if denied is not None:
        return denied
    changes = list(
        ProductArchiveBomPriceChange.objects.filter(product_id=item.pk)
        .prefetch_related("notes")
        .order_by("-id")
    )
    read_state = ProductArchiveBomPriceReadState.objects.filter(
        product_id=item.pk,
        user_id=request_user_id(request),
    ).first()
    latest_change = changes[0] if changes else None
    return json_response({
        "ok": True,
        "product": {
            "id": item.pk,
            "name": item.name,
            "shortName": item.short_name,
            "model": item.model,
            "kingdeeCode": product_kingdee_code(item),
        },
        "summary": bom_price_change_summary(
            latest_change,
            read_state.last_read_change_id if read_state is not None else None,
        ),
        "items": [bom_price_change_to_dict(change) for change in changes],
        "readAt": read_state.read_at.isoformat() if read_state is not None and read_state.read_at else "",
    })


@csrf_exempt
def product_bom_price_history_read(request, pk):
    if request.method != "POST":
        return method_not_allowed()
    user_id = request_user_id(request)
    if not user_id:
        return bad_request("无法识别当前用户", status=401)
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_bom_price_history_access(request, item)
    if denied is not None:
        return denied
    with transaction.atomic():
        latest_change = ProductArchiveBomPriceChange.objects.filter(
            product_id=item.pk,
        ).order_by("-id").first()
        read_at = timezone.now()
        if latest_change is not None:
            read_state, _created = ProductArchiveBomPriceReadState.objects.update_or_create(
                product_id=item.pk,
                user_id=user_id,
                defaults={
                    "last_read_change": latest_change,
                    "read_at": read_at,
                },
            )
        else:
            read_state = None
    return json_response({
        "ok": True,
        "summary": bom_price_change_summary(
            latest_change,
            read_state.last_read_change_id if read_state is not None else None,
        ),
        "readAt": read_state.read_at.isoformat() if read_state is not None and read_state.read_at else "",
    })


@csrf_exempt
def product_bom_price_history_notes(request, pk, change_id):
    if request.method != "POST":
        return method_not_allowed()
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求内容格式错误")
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_bom_price_history_access(request, item)
    if denied is not None:
        return denied
    actor_user_id, actor_name = request_actor_profile(request)
    with transaction.atomic():
        change = ProductArchiveBomPriceChange.objects.select_for_update().filter(
            pk=change_id,
            product_id=item.pk,
        ).first()
        if change is None:
            return bad_request("BOM价格历史不存在", status=404)
        try:
            note = record_bom_price_change_note(
                change,
                payload.get("changeNote"),
                created_by=actor_user_id,
                created_by_name=actor_name,
            )
        except ValueError as exc:
            return bad_request(str(exc))
    return json_response({"ok": True, "item": bom_price_change_note_to_dict(note)}, status=201)


def product_image_download_extension(image_url, body):
    raw_url = text(image_url)
    suffix = "" if raw_url.lower().startswith("data:image/") else Path(urlsplit(raw_url).path).suffix.lower()
    if suffix == ".jpeg":
        return ".jpg"
    if suffix in {".jpg", ".png", ".gif", ".webp", ".bmp"}:
        return suffix
    header = bytes(body[:16])
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header[:6] in {b"GIF87a", b"GIF89a"}:
        return ".gif"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp"
    if header.startswith(b"BM"):
        return ".bmp"
    return ".jpg"


@csrf_exempt
def product_images_download(request, pk):
    if request.method != "POST":
        return method_not_allowed()
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_product_managed_domain_access(request, item=item)
    if denied is not None:
        return denied
    permissions = product_field_permissions_for_item(request, item)
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    raw_slots = payload.get("slots")
    if not isinstance(raw_slots, list):
        return bad_request("请选择需要下载的图片")

    requested_slots = []
    seen_slots = set()
    for raw_slot in raw_slots:
        slot = normalize_product_image_slot(raw_slot)
        if not slot:
            return bad_request("图片选择项无效")
        if slot in seen_slots:
            continue
        seen_slots.add(slot)
        requested_slots.append(slot)
    if not requested_slots:
        return bad_request("请至少选择一张图片")
    if len(requested_slots) > PRODUCT_OTHER_IMAGE_LIMIT + PRODUCT_DETAIL_IMAGE_SLOT_COUNT + 2:
        return bad_request("选择的图片数量过多")
    for slot in requested_slots:
        if not field_permission_is_visible(permissions, product_image_field_key(slot)):
            return bad_request(f"当前无{product_image_field_label(slot)}权限", status=403)

    available_slots = product_image_slots(item)
    requested_slot_set = set(requested_slots)
    ordered_slots = [slot for slot in available_slots if slot in requested_slot_set]
    if len(ordered_slots) != len(requested_slot_set):
        return bad_request("产品图片已发生变化，请关闭窗口后重新选择", status=409)

    product_short_name = safe_filename_part(item.short_name or item.name or str(item.pk), "产品")
    product_model = safe_filename_part(item.model or str(item.pk), "未填写")
    folder_name = f"{product_short_name}_{product_model}图片"
    archive_filename = f"{folder_name}.zip"
    archive_file = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024, mode="w+b")
    total_bytes = 0
    try:
        with zipfile.ZipFile(archive_file, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as package:
            for index, slot in enumerate(ordered_slots, start=1):
                image_url = product_image_slot_url(item, slot)
                try:
                    image_body = read_image_bytes(image_url)
                except (FileNotFoundError, OSError, ValueError):
                    raise ValueError(f"第{index}张图片暂时无法下载") from None
                if not image_body or len(image_body) > PRODUCT_ARCHIVE_FILE_MAX_SIZE:
                    raise ValueError(f"第{index}张图片大小无效")
                total_bytes += len(image_body)
                if total_bytes > PRODUCT_IMAGE_DOWNLOAD_MAX_TOTAL_BYTES:
                    raise ValueError("所选图片总大小不能超过512MB")
                extension = product_image_download_extension(image_url, image_body)
                package.writestr(
                    f"{folder_name}/{product_short_name}_图片{index}{extension}",
                    image_body,
                )
        archive_file.seek(0)
    except (OSError, ValueError, zipfile.LargeZipFile) as exc:
        archive_file.close()
        return bad_request(str(exc) or "产品图片打包失败", status=409)

    response = FileResponse(archive_file, content_type="application/zip")
    response["Content-Disposition"] = (
        f"attachment; filename=product-images.zip; filename*=UTF-8''{quote(archive_filename)}"
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Product-Image-Count"] = str(len(ordered_slots))
    return response


@csrf_exempt
def product_image_variant(request, pk):
    if request.method not in {"GET", "HEAD"}:
        return method_not_allowed()
    item = ProductArchiveProduct.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("产品不存在", status=404)
    denied = require_product_managed_domain_access(request, item=item)
    if denied is not None:
        return denied
    slot = normalize_product_image_slot(request.GET.get("slot") or "cover")
    variant = normalize_product_image_variant(request.GET.get("variant") or "thumbnail")
    if not slot or not variant:
        return bad_request("图片规格参数不正确")
    permissions = product_field_permissions_for_item(request, item)
    if not field_permission_is_visible(permissions, product_image_field_key(slot)):
        return bad_request(f"当前无{product_image_field_label(slot)}权限", status=403)
    if not product_image_slot_url(item, slot):
        return bad_request("产品图片不存在", status=404)
    try:
        body = read_product_image_variant(item, slot, variant)
    except (FileNotFoundError, OSError, ValueError):
        return bad_request("产品图片暂时不可用", status=404)
    response = HttpResponse(b"" if request.method == "HEAD" else body, content_type="image/jpeg")
    response["Content-Length"] = str(len(body))
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@csrf_exempt
def parameters(request):
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        queryset = visible_templates(archive_queryset(ProductArchiveParameter, request), request)
        managed_domains = effective_product_managed_domain_names(request)
        allowed_product_ids = None if managed_domains is None else {
            str(value)
            for value in ProductArchiveProduct.objects.filter(product_domain__in=managed_domains).values_list("pk", flat=True)
        }
        queryset = filter_parameter_collection_queryset(request, queryset, managed_domains)
        if pagination_requested(request):
            try:
                result = paginated_queryset_payload(
                    request,
                    queryset,
                    lambda rows: parameters_to_dicts(rows, allowed_product_ids),
                    default_page_size=20,
                )
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        return json_response({"ok": True, "items": parameters_to_dicts(queryset, allowed_product_ids)})
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        code = text(payload.get("id"))
        if not code:
            return bad_request("参数编号必填")
        if ProductArchiveParameter.objects.filter(code=code).exists() or ProductArchiveProductParameter.objects.filter(code=code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        validate_parameter_required_payload(payload)
        with transaction.atomic():
            item = upsert_parameter(payload, create_only=True)
            history_item = record_archive_mutation(
                request,
                "parameter",
                item,
                "新增参数",
                after=parameter_to_dict(item),
            )
    except IntegrityError:
        return bad_request("参数编号已存在，请更换", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "item": parameter_to_dict(item),
        "historyItem": history_to_dict(history_item, request),
    }, status=201)


@csrf_exempt
def sensitive_words(request):
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        queryset = ProductArchiveSensitiveWord.objects.all()
        keyword = normalize_sensitive_word_value(request.GET.get("q"))
        if keyword:
            queryset = queryset.filter(word__icontains=keyword)
        if pagination_requested(request):
            try:
                result = paginated_queryset_payload(request, queryset, lambda rows: [sensitive_word_to_dict(item) for item in rows])
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        return json_response({"ok": True, "items": [sensitive_word_to_dict(item) for item in queryset]})
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        with transaction.atomic():
            item = save_sensitive_word_payload(payload, request)
    except IntegrityError:
        return bad_request("敏感词已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc), status=409 if "已存在" in str(exc) else 400)
    return json_response({"ok": True, "item": sensitive_word_to_dict(item)}, status=201)


@csrf_exempt
def sensitive_word_detail(request, pk):
    item = ProductArchiveSensitiveWord.objects.filter(pk=pk).first()
    if item is None:
        return bad_request("敏感词不存在", status=404)
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        return json_response({"ok": True, "item": sensitive_word_to_dict(item)})
    if request.method in {"PUT", "PATCH"}:
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        try:
            with transaction.atomic():
                item = ProductArchiveSensitiveWord.objects.select_for_update().filter(pk=pk).first()
                if item is None:
                    return bad_request("敏感词不存在", status=404)
                conflict = required_revision_conflict_response(payload, item)
                if conflict is not None:
                    return conflict
                item = save_sensitive_word_payload(payload, request, item)
        except IntegrityError:
            return bad_request("敏感词已存在", status=409)
        except ValueError as exc:
            return bad_request(str(exc), status=409 if "已存在" in str(exc) else 400)
        return json_response({"ok": True, "item": sensitive_word_to_dict(item)})
    if request.method == "DELETE":
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        with transaction.atomic():
            item = ProductArchiveSensitiveWord.objects.select_for_update().filter(pk=pk).first()
            if item is None:
                return bad_request("敏感词不存在", status=404)
            conflict = required_revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            item.delete()
        return json_response({"ok": True, "id": pk})
    return method_not_allowed()


BASE_BOM_MATERIAL_CATEGORY_OPTIONS = ("组件", "零件", "原材料")
BASE_BOM_SUPPLY_TYPE_OPTIONS = ("自制", "外购", "委外")
BASE_BOM_STATUS_OPTIONS = ("启用", "废弃")
BASE_BOM_GROSS_WEIGHT_RATIO = Decimal("1.3")
BASE_BOM_WEIGHT_QUANTUM = Decimal("0.000001")
BASE_BOM_GROSS_WEIGHT_MAX = Decimal("999999999999")
BASE_BOM_ABNORMAL_GROSS_WEIGHT_RATIO = Decimal("3")
BOM_CONFIRMATION_VALID_MONTHS = 6

BOM_CONFIRMATION_SPECS = (
    {
        "prefix": "drawing",
        "label": "图纸确认",
        "confirmed_field": "drawing_confirmed",
        "confirmed_at_field": "drawing_confirmed_at",
        "confirmed_by_field": "drawing_confirmed_by",
        "confirmed_by_name_field": "drawing_confirmed_by_name",
    },
    {
        "prefix": "workshopSample",
        "label": "车间打样确认",
        "confirmed_field": "workshop_sample_confirmed",
        "confirmed_at_field": "workshop_sample_confirmed_at",
        "confirmed_by_field": "workshop_sample_confirmed_by",
        "confirmed_by_name_field": "workshop_sample_confirmed_by_name",
    },
)


def add_calendar_months(value, months):
    """Add calendar months while keeping the date valid at month end."""
    if value is None:
        return None
    month_index = value.month - 1 + int(months)
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def bom_confirmation_expiration(confirmed_at):
    if confirmed_at is None:
        return None
    if timezone.is_naive(confirmed_at):
        confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
    return add_calendar_months(confirmed_at, BOM_CONFIRMATION_VALID_MONTHS)


def normalize_bom_confirmation_flag(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off"}:
            return False
    raise ValueError(f"{label}必须是布尔值")


def normalize_bom_confirmation_request(payload, *, partial=True):
    result = {}
    payload = payload or {}
    for spec in BOM_CONFIRMATION_SPECS:
        key = f"{spec['prefix']}Confirmed"
        if partial and key not in payload:
            continue
        if not partial and key not in payload:
            result[spec["prefix"]] = False
            continue
        result[spec["prefix"]] = normalize_bom_confirmation_flag(payload.get(key), spec["label"])
    return result


def expire_bom_confirmations(item, now=None):
    """Lazily persist expired flags without changing the material revision."""
    if item is None:
        return set()
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    expired = set()
    updates = {}
    for spec in BOM_CONFIRMATION_SPECS:
        confirmed_at = getattr(item, spec["confirmed_at_field"], None)
        if timezone.is_naive(confirmed_at) if confirmed_at is not None else False:
            confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
        expires_at = bom_confirmation_expiration(confirmed_at)
        if not bool(getattr(item, spec["confirmed_field"], False)):
            continue
        if confirmed_at is not None and expires_at is not None and now >= expires_at:
            expired.add(spec["prefix"])
            updates[spec["confirmed_field"]] = False
        elif confirmed_at is None:
            updates[spec["confirmed_field"]] = False
    if updates and getattr(item, "pk", None):
        for field, value in updates.items():
            from .bom_split import persist_expired_confirmation
            persist_expired_confirmation(ProductArchiveBaseBomMaterial, item.pk, field, value)
            setattr(item, field, value)
    return expired


def bom_confirmation_payload(item, now=None):
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    expire_bom_confirmations(item, now)
    data = {"bomConfirmationValidityMonths": BOM_CONFIRMATION_VALID_MONTHS}
    for spec in BOM_CONFIRMATION_SPECS:
        confirmed_at = getattr(item, spec["confirmed_at_field"], None)
        if timezone.is_naive(confirmed_at) if confirmed_at is not None else False:
            confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
        expires_at = bom_confirmation_expiration(confirmed_at)
        expired = bool(confirmed_at and expires_at and now >= expires_at)
        confirmed = bool(getattr(item, spec["confirmed_field"], False)) and not expired and confirmed_at is not None
        status = "已确认" if confirmed else ("已过期" if expired else "未确认")
        prefix = spec["prefix"]
        data.update({
            f"{prefix}Confirmed": confirmed,
            f"{prefix}ConfirmedAt": timezone.localtime(confirmed_at).isoformat() if confirmed_at else "",
            f"{prefix}ConfirmationExpiresAt": timezone.localtime(expires_at).isoformat() if expires_at else "",
            f"{prefix}ConfirmationStatus": status,
            f"{prefix}ConfirmedBy": text(getattr(item, spec["confirmed_by_name_field"], "") or getattr(item, spec["confirmed_by_field"], "")),
            f"{prefix}ConfirmedById": text(getattr(item, spec["confirmed_by_field"], "")),
            f"{prefix}ConfirmationExpired": expired,
        })
    return data


def apply_bom_confirmation_request(item, payload, user_id, user_name, now=None, *, partial=True):
    requested = normalize_bom_confirmation_request(payload, partial=partial)
    if not requested:
        return []
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    changed_fields = []
    for spec in BOM_CONFIRMATION_SPECS:
        prefix = spec["prefix"]
        if prefix not in requested:
            continue
        confirmed = requested[prefix]
        if confirmed:
            current_at = getattr(item, spec["confirmed_at_field"], None)
            current_expires_at = bom_confirmation_expiration(current_at)
            current_is_valid = bool(getattr(item, spec["confirmed_field"], False)) and bool(
                current_at and current_expires_at and now < current_expires_at
            )
            desired = {
                spec["confirmed_field"]: True,
                spec["confirmed_at_field"]: current_at if current_is_valid else now,
                spec["confirmed_by_field"]: getattr(item, spec["confirmed_by_field"], "") if current_is_valid else user_id,
                spec["confirmed_by_name_field"]: getattr(item, spec["confirmed_by_name_field"], "") if current_is_valid else user_name,
            }
        else:
            desired = {
                spec["confirmed_field"]: False,
                spec["confirmed_at_field"]: None,
                spec["confirmed_by_field"]: "",
                spec["confirmed_by_name_field"]: "",
            }
        for field, value in desired.items():
            if getattr(item, field) != value:
                setattr(item, field, value)
                changed_fields.append(field)
    return changed_fields


def optional_decimal_to_text(value):
    if value is None:
        return ""
    try:
        normalized = Decimal(value).normalize()
    except (InvalidOperation, ValueError):
        return text(value)
    result = format(normalized, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def normalize_base_bom_choice(value, options, label, *, required=False, default=""):
    raw = text(value)
    if not raw and default:
        raw = default
    if not raw and not required:
        return ""
    if raw not in options:
        raise ValueError(f"{label}必须是{'、'.join(options)}")
    return raw


def normalize_base_bom_workshop_processes(value, label="车间工艺"):
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        raw_values = value
    elif isinstance(value, str):
        raw_values = value.replace("->", "→").split("→")
    else:
        raise ValueError(f"{label}必须是有序列表")
    result = []
    for raw_value in raw_values:
        process = bounded_text(raw_value, 16, label)
        if not process:
            continue
        if process not in BASE_BOM_WORKSHOP_PROCESS_OPTIONS:
            raise ValueError(f"{label}必须是{'、'.join(BASE_BOM_WORKSHOP_PROCESS_OPTIONS)}")
        if process not in result:
            result.append(process)
    return result


def base_bom_workshop_process_text(value):
    return " → ".join(normalize_base_bom_workshop_processes(value))


def normalize_base_bom_decimal(value, label):
    raw = text(value)
    if not raw:
        return None
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not result.is_finite() or result < 0:
        raise ValueError(f"{label}不能小于0")
    if result > Decimal("999999999999"):
        raise ValueError(f"{label}不能超过999999999999")
    if result.as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return result.quantize(Decimal("0.000001"))


def default_base_bom_gross_weight(net_weight):
    """Return the default gross weight for a BOM material's net weight."""
    if net_weight is None or net_weight == "":
        return None
    try:
        net = Decimal(net_weight)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("净重必须是有效数字") from None
    if not net.is_finite() or net < 0:
        raise ValueError("净重不能小于0")
    gross = (net * BASE_BOM_GROSS_WEIGHT_RATIO).quantize(
        BASE_BOM_WEIGHT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    if gross > BASE_BOM_GROSS_WEIGHT_MAX:
        raise ValueError("净重换算后的毛重不能超过999999999999")
    return gross


def base_bom_related_product_rows_to_dicts(item, request=None):
    if item is None:
        return []
    nodes = list(
        ProductArchiveStandardBomNode.objects.select_related("bom__product")
        .filter(material_id=item.pk, bom__product__deleted_at__isnull=True)
        .order_by("created_at", "id")
    )
    if not nodes:
        return []
    first_node_by_product_id = {}
    for node in nodes:
        first_node_by_product_id.setdefault(node.bom.product_id, node)
    related_nodes = list(first_node_by_product_id.values())
    allowed_product_ids = None
    if request is not None:
        product_ids = [node.bom.product_id for node in related_nodes]
        allowed_product_ids = set(
            filter_product_queryset_by_managed_domains(
                ProductArchiveProduct.objects.filter(pk__in=product_id_ints(product_ids), deleted_at__isnull=True),
                request,
            ).values_list("pk", flat=True)
        )
    permission_cache = {} if request is not None else None
    rows = []
    for index, node in enumerate(related_nodes):
        product = node.bom.product
        if allowed_product_ids is not None and product.pk not in allowed_product_ids:
            continue
        product_data = product_directory_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product, cache=permission_cache),
        )
        is_initial = index == 0
        product_data.update({
            "productId": product.pk,
            "standardBomId": node.bom_id,
            "boundAt": node.created_at.isoformat() if node.created_at else "",
            "relationType": "新增件" if is_initial else "借用件",
            "isInitialBomProduct": is_initial,
        })
        rows.append(product_data)
    return rows


def base_bom_material_status(item):
    return "废弃" if item.deleted_at is not None else "启用"


def base_bom_material_to_dict(item, *, include_related=False, request=None):
    data = {
        "id": item.pk,
        "materialCode": item.material_code,
        "drawingNumber": item.drawing_number or "",
        "materialName": item.material_name,
        "materialSpec": item.material_spec,
        "unit": item.unit,
        "materialCategory": item.material_category,
        "supplyType": item.supply_type,
        "subjectLevelOne": item.subject_level_one,
        "subjectLevelTwo": item.subject_level_two,
        "subjectLevelThree": item.subject_level_three,
        "materialStatus": base_bom_material_status(item),
        "workshopProcess": normalize_base_bom_workshop_processes(item.workshop_process),
        "newMaterialCode": item.new_material_code,
        "materialFullName": item.material_full_name,
        "materialShortName": item.material_short_name,
        "materialMaterial": item.material_material,
        "netWeight": optional_decimal_to_text(item.net_weight),
        "grossWeight": optional_decimal_to_text(item.gross_weight),
        "timedWorkHours": optional_decimal_to_text(item.timed_work_hours),
        "timedWorkPrice": optional_decimal_to_text(item.timed_work_price),
        "pieceWorkHours": optional_decimal_to_text(item.piece_work_hours),
        "pieceWorkPrice": optional_decimal_to_text(item.piece_work_price),
        "partCycleDays": optional_decimal_to_text(item.part_cycle_days),
        "processingTimeHours": optional_decimal_to_text(item.processing_time_hours),
        "remark": item.remark,
        "createdBy": item.created_by_name or item.created_by,
        "createdById": item.created_by,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedBy": item.updated_by_name or item.updated_by or item.created_by_name or item.created_by,
        "updatedById": item.updated_by,
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "revision": item_revision(item),
    }
    data.update(bom_confirmation_payload(item))
    if include_related:
        data["relatedProducts"] = base_bom_related_product_rows_to_dicts(item, request=request)
    return data


def product_bom_material_rows_to_dicts(product):
    if product is None:
        return []
    bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if bom is None:
        return []
    rows = []
    for index, raw_row in enumerate(standard_bom_exploded_rows(bom)):
        row = dict(raw_row)
        row.update({
            "id": row["materialId"],
            "nodeId": raw_row.get("id"),
            "productId": product.pk,
            "sortOrder": index + 1,
            "revision": row.get("materialRevision", ""),
        })
        rows.append(row)
    return rows


def product_bom_combination_item_to_dict(item):
    data = base_bom_material_to_dict(item.material)
    data.update({
        "materialId": item.material_id,
        "combinationItemId": item.pk,
        "combinationItemRevision": item_revision(item),
        "quantity": decimal_quantity_to_text(item.quantity),
    })
    return data


def product_bom_available_quantities(product):
    return {
        int(row["materialId"]): Decimal(str(row["quantity"]))
        for row in product_bom_material_rows_to_dicts(product)
    }


def product_bom_combination_quantity_warnings(items, available_quantities):
    warnings = []
    for item in items:
        required_quantity = item.quantity
        material = item.material
        missing_from_product_bom = item.material_id not in available_quantities
        material_discarded = material.deleted_at is not None
        available_quantity = (
            Decimal("0")
            if missing_from_product_bom or material_discarded
            else available_quantities[item.material_id]
        )
        if required_quantity <= available_quantity:
            continue
        warnings.append({
            "materialId": material.pk,
            "materialCode": material.material_code,
            "materialName": material.material_name,
            "availableQuantity": decimal_quantity_to_text(available_quantity),
            "requiredQuantity": decimal_quantity_to_text(required_quantity),
            "shortageQuantity": decimal_quantity_to_text(required_quantity - available_quantity),
            "missingFromProductBom": missing_from_product_bom,
            "materialDiscarded": material_discarded,
        })
    return warnings


def request_can_edit_bom_combination(request, combination):
    if request is None:
        return True
    if request_is_product_archive_admin(request):
        return True
    if not combination.bom_group_id:
        return False
    accessible_ids = {
        group.pk
        for group in accessible_bom_groups_for_request(request)
    }
    return combination.bom_group_id in accessible_ids


def product_bom_combination_to_dict(combination, request=None, available_quantities=None):
    items = list(getattr(combination, "prefetched_items", None) or combination.items.select_related("material").all())
    if available_quantities is None:
        available_quantities = product_bom_available_quantities(combination.product)
    bom_group = getattr(combination, "bom_group", None)
    return {
        "id": combination.pk,
        "productId": combination.product_id,
        "bomGroupId": str(combination.bom_group_id or ""),
        "bomGroupName": bom_group.name if bom_group is not None else "",
        "name": combination.name,
        "remark": combination.remark,
        "sortOrder": combination.sort_order,
        "createdBy": combination.created_by_name or combination.created_by,
        "createdById": combination.created_by,
        "createdAt": combination.created_at.isoformat() if combination.created_at else "",
        "updatedBy": combination.updated_by_name or combination.updated_by or combination.created_by_name or combination.created_by,
        "updatedById": combination.updated_by,
        "updatedAt": combination.updated_at.isoformat() if combination.updated_at else "",
        "revision": item_revision(combination),
        "items": [product_bom_combination_item_to_dict(item) for item in items],
        "quantityWarnings": product_bom_combination_quantity_warnings(items, available_quantities),
        "canEdit": request_can_edit_bom_combination(request, combination),
    }


def product_bom_combination_rows_to_dicts(product, request=None):
    if product is None:
        return []
    queryset = ProductArchiveProductBomCombination.objects.filter(product_id=product.pk).select_related("bom_group", "product")
    if request is not None and not request_is_product_archive_admin(request):
        accessible_ids = [group.pk for group in accessible_bom_groups_for_request(request)]
        if not accessible_ids:
            return []
        queryset = queryset.filter(bom_group_id__in=accessible_ids)
    combinations = list(queryset.order_by("bom_group__sort_order", "sort_order", "id"))
    if not combinations:
        return []
    items_by_combination_id = {}
    items = (
        ProductArchiveProductBomCombinationItem.objects
        .select_related("material")
        .filter(combination_id__in=[item.pk for item in combinations])
        .order_by("sort_order", "id")
    )
    for item in items:
        items_by_combination_id.setdefault(item.combination_id, []).append(item)
    for combination in combinations:
        combination.prefetched_items = items_by_combination_id.get(combination.pk, [])
    available_quantities = product_bom_available_quantities(product)
    return [
        product_bom_combination_to_dict(
            combination,
            request=request,
            available_quantities=available_quantities,
        )
        for combination in combinations
    ]


STANDARD_BOM_NODE_TYPE_LABELS = dict(ProductArchiveStandardBomNode.NODE_TYPE_CHOICES)
STANDARD_BOM_NODE_TYPES = set(STANDARD_BOM_NODE_TYPE_LABELS)
STANDARD_BOM_MAX_NODES = 1000
STANDARD_BOM_IMPORT_MAX_SIZE = 5 * 1024 * 1024
STANDARD_BOM_IMPORT_COLUMNS = (
    ("sourceLevel", "层次"),
    ("materialCode", "物料代码"),
    ("materialName", "物料名称"),
    ("materialSpec", "物料规格"),
    ("materialCategory", "物料分类"),
    ("supplyType", "来源类型"),
    ("unit", "单位"),
    ("quantity", "基本数量"),
    ("workshopProcess", "车间工艺"),
    ("remark", "备注"),
)
STANDARD_BOM_IMPORT_LABELS = tuple(label for _key, label in STANDARD_BOM_IMPORT_COLUMNS)
STANDARD_BOM_IMPORT_KEY_BY_LABEL = {label: key for key, label in STANDARD_BOM_IMPORT_COLUMNS}
STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS = (
    ("new_material_code", "物料新代码（新BOM系统）", 128, True),
    ("material_full_name", "物料全称", 255, False),
    ("material_short_name", "物料简称", 255, False),
    ("material_material", "材料", 255, False),
    ("subject_level_one", "一级科目", 128, False),
    ("subject_level_two", "二级科目", 128, False),
    ("subject_level_three", "三级科目", 128, False),
)
STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS = (
    ("net_weight", "净重"),
    ("gross_weight", "毛重"),
    ("timed_work_hours", "计时工时（时）"),
    ("timed_work_price", "计时工价（元）"),
    ("piece_work_hours", "计件工时（时）"),
    ("piece_work_price", "计件工价（元）"),
    ("part_cycle_days", "零件周期（天）"),
    ("processing_time_hours", "加工时间（小时）"),
)
STANDARD_BOM_IMPORT_MATERIAL_LABELS = tuple(
    label
    for _field, label, *_rest in (
        *STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS,
        *STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS,
    )
)
STANDARD_BOM_IMPORT_RECOGNIZED_LABELS = (
    *STANDARD_BOM_IMPORT_LABELS,
    *STANDARD_BOM_IMPORT_MATERIAL_LABELS,
)
STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET = set(STANDARD_BOM_IMPORT_RECOGNIZED_LABELS)
STANDARD_BOM_IMPORT_HEADER_LABEL_SET = {
    *STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET,
    "合计数量",
    "物料名称 / 规格",
}
STANDARD_BOM_IMPORT_LABEL_ALIASES = {
    "序号": "层次",
    "本级数量": "基本数量",
    "累计数量": "合计数量",
}
STANDARD_BOM_EXPORT_LABELS = (
    "层次",
    "物料名称",
    "物料代码",
    "物料规格",
    "物料分类",
    "来源类型",
    "一级科目",
    "二级科目",
    "三级科目",
    "单位",
    "基本数量",
    "合计数量",
    "车间工艺",
    "备注",
)
STANDARD_BOM_EXPORT_COLUMN_WIDTHS = {
    "层次": 10,
    "物料名称": 34,
    "物料代码": 22,
    "物料规格": 34,
    "物料分类": 14,
    "来源类型": 14,
    "一级科目": 18,
    "二级科目": 20,
    "三级科目": 24,
    "单位": 12,
    "基本数量": 14,
    "合计数量": 14,
    "车间工艺": 16,
    "备注": 28,
}

# 模板字段与导入器保持一致；选项使用模板内的静态说明，不关联系统业务数据。
STANDARD_BOM_IMPORT_TEMPLATE_LABELS = (
    "层次",
    "物料名称",
    "物料代码",
    "物料规格",
    "物料分类",
    "来源类型",
    "一级科目",
    "二级科目",
    "三级科目",
    "单位",
    "基本数量",
    "合计数量",
    "车间工艺",
    "物料新代码（新BOM系统）",
    "物料全称",
    "物料简称",
    "材料",
    "净重",
    "毛重",
    "计时工时（时）",
    "计时工价（元）",
    "计件工时（时）",
    "计件工价（元）",
    "备注",
)


def standard_bom_export_filename(product):
    def safe_part(value):
        part = re.sub(r'[\\/:*?"<>|]+', "_", text(value)).strip(" .")
        return part or "-"

    kingdee_code = safe_part(product_kingdee_code(product, getattr(product, "payload", None)) or str(getattr(product, "pk", "")))
    short_name = safe_part(getattr(product, "short_name", "") or getattr(product, "name", ""))
    model = safe_part(getattr(product, "model", ""))
    return f"BOM_{kingdee_code}_{short_name}_{model}.xlsx"


STANDARD_BOM_SOURCE_TEXT_FIELDS = {
    "层次": ("source_level", 32, "层次"),
    "辅助属性": ("auxiliary_property", 500, "辅助属性"),
    "物料属性": ("material_property", 64, "物料属性"),
    "常用单位": ("common_unit", 64, "常用单位"),
    "位置号": ("position_number", 255, "位置号"),
    "坯料尺寸": ("blank_size", 500, "坯料尺寸"),
    "子项类型": ("child_item_type", 64, "子项类型"),
    "工序号": ("operation_number", 128, "工序号"),
    "工序": ("operation_name", 255, "工序"),
    "工位": ("workstation", 255, "工位"),
    "发料仓库": ("issue_warehouse", 255, "发料仓库"),
    "关键件标志": ("critical_part_flag", 32, "关键件标志"),
    "使用状态": ("usage_status", 64, "使用状态"),
    "是否禁用": ("disabled_flag", 32, "是否禁用"),
    "备注1": ("remark_1", 5000, "备注1"),
    "备注2": ("remark_2", 5000, "备注2"),
    "备注3": ("remark_3", 5000, "备注3"),
    "是否倒冲": ("backflush_flag", 32, "是否倒冲"),
    "跳层": ("skip_level_flag", 32, "跳层"),
    "存在替代关系": ("substitute_relation_flag", 32, "存在替代关系"),
}
STANDARD_BOM_SOURCE_DECIMAL_FIELDS = {
    "基本单位用量": ("base_unit_quantity", "基本单位用量", Decimal("99999999999999")),
    "用量": ("usage_quantity", "用量", Decimal("99999999999999")),
    "常用用量": ("common_quantity", "常用用量", Decimal("99999999999999")),
    "计划百分比(%)": ("plan_percentage", "计划百分比", Decimal("999999")),
    "损耗率(%)": ("scrap_rate", "损耗率", Decimal("999999")),
    "坯料数": ("blank_quantity", "坯料数", Decimal("99999999999999")),
}
STANDARD_BOM_SOURCE_DATE_FIELDS = {
    "生效日期": ("effective_date", "生效日期"),
    "失效日期": ("expiry_date", "失效日期"),
}
STANDARD_BOM_MATERIAL_IDENTITY_FIELDS = {
    "material_code": "物料代码",
    "drawing_number": "图号",
    "material_spec": "物料规格",
    "unit": "单位",
    "material_category": "物料分类",
    "supply_type": "来源类型",
    "material_status": "启用状态",
}


def normalize_standard_bom_quantity(value, label="数量"):
    raw = text(value)
    if not raw:
        raise ValueError(f"{label}必填")
    try:
        quantity = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError(f"{label}必须大于0")
    if quantity > Decimal("9999999999"):
        raise ValueError(f"{label}不能超过9999999999")
    if quantity.normalize().as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return quantity.quantize(Decimal("0.000001"))


def normalize_standard_bom_source_decimal(value, label, max_value):
    raw = text(value)
    if not raw:
        return None
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not result.is_finite() or result < 0:
        raise ValueError(f"{label}必须是大于或等于0的有效数字")
    if result > max_value:
        raise ValueError(f"{label}数值过大")
    if result.normalize().as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return result.quantize(Decimal("0.000001"))


def normalize_standard_bom_source_date(value, label):
    raw = text(value)
    if not raw:
        return None
    for date_format in ("%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(raw, date_format).date()
        except ValueError:
            continue
    try:
        serial = Decimal(raw)
        if serial == serial.to_integral_value() and Decimal("1") <= serial <= Decimal("2958465"):
            return date_type(1899, 12, 30) + timedelta(days=int(serial))
    except (InvalidOperation, ValueError, OverflowError):
        pass
    raise ValueError(f"{label}格式无效，请使用YYYY/MM/DD")


def normalize_standard_bom_source_payload(value):
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise ValueError("BOM导入字段格式错误")
    normalized = {}
    for raw_label, raw_value in value.items():
        label = STANDARD_BOM_IMPORT_LABEL_ALIASES.get(raw_label, raw_label)
        if label not in STANDARD_BOM_IMPORT_LABELS:
            continue
        normalized[label] = bounded_text(raw_value, 5000, label)
    return normalized


def standard_bom_source_model_fields(source_payload):
    normalized = normalize_standard_bom_source_payload(source_payload)
    if not normalized:
        return {}
    fields = {"source_payload": normalized}
    for label, (model_field, max_length, field_label) in STANDARD_BOM_SOURCE_TEXT_FIELDS.items():
        fields[model_field] = bounded_text(normalized.get(label), max_length, field_label)
    for label, (model_field, field_label, max_value) in STANDARD_BOM_SOURCE_DECIMAL_FIELDS.items():
        fields[model_field] = normalize_standard_bom_source_decimal(
            normalized.get(label),
            field_label,
            max_value,
        )
    for label, (model_field, field_label) in STANDARD_BOM_SOURCE_DATE_FIELDS.items():
        fields[model_field] = normalize_standard_bom_source_date(normalized.get(label), field_label)
    return fields


def infer_standard_bom_node_type(material):
    category = text(getattr(material, "material_category", ""))
    supply_type = text(getattr(material, "supply_type", ""))
    if category == "组件":
        return ProductArchiveStandardBomNode.NODE_COMPONENT
    if category == "原材料":
        return ProductArchiveStandardBomNode.NODE_MATERIAL
    if supply_type == "外购":
        return ProductArchiveStandardBomNode.NODE_PURCHASED
    return ProductArchiveStandardBomNode.NODE_PART


def material_has_standard_bom_reference(material):
    if material is None:
        return False
    return (
        ProductArchiveStandardBomNode.objects.filter(material_id=material.pk).exists()
        or ProductArchiveProductBomCombinationItem.objects.filter(material_id=material.pk).exists()
    )


def changed_standard_bom_material_identity_labels(material, fields):
    if material is None or not isinstance(fields, dict):
        return []
    return [
        label
        for field, label in STANDARD_BOM_MATERIAL_IDENTITY_FIELDS.items()
        if field in fields and getattr(material, field) != fields[field]
    ]


def standard_bom_material_ids(materials):
    material_ids = [item.pk for item in materials if item is not None]
    if not material_ids:
        return set()
    return set(
        ProductArchiveStandardBomNode.objects.filter(
            material_id__in=material_ids,
        ).values_list("material_id", flat=True)
    )


def standard_bom_node_base_payload(node):
    material = node.material
    return {
        "id": node.pk,
        "parentId": node.parent_id,
        "materialId": material.pk,
        "materialRevision": item_revision(material),
        "materialCode": material.material_code,
        "drawingNumber": material.drawing_number or "",
        "materialName": material.material_name,
        "materialSpec": material.material_spec,
        "unit": material.unit,
        "materialCategory": material.material_category,
        "supplyType": material.supply_type,
        "subjectLevelOne": material.subject_level_one,
        "subjectLevelTwo": material.subject_level_two,
        "subjectLevelThree": material.subject_level_three,
        "materialStatus": base_bom_material_status(material),
        "deleted": material.deleted_at is not None,
        "deletedAt": material.deleted_at.isoformat() if material.deleted_at else "",
        "workshopProcess": normalize_base_bom_workshop_processes(material.workshop_process),
        "newMaterialCode": material.new_material_code,
        "materialFullName": material.material_full_name,
        "materialShortName": material.material_short_name,
        "materialMaterial": material.material_material,
        "netWeight": optional_decimal_to_text(material.net_weight),
        "grossWeight": optional_decimal_to_text(material.gross_weight),
        "timedWorkHours": optional_decimal_to_text(material.timed_work_hours),
        "timedWorkPrice": optional_decimal_to_text(material.timed_work_price),
        "pieceWorkHours": optional_decimal_to_text(material.piece_work_hours),
        "pieceWorkPrice": optional_decimal_to_text(material.piece_work_price),
        "partCycleDays": optional_decimal_to_text(material.part_cycle_days),
        "processingTimeHours": optional_decimal_to_text(material.processing_time_hours),
        **bom_confirmation_payload(material),
        "nodeType": node.node_type,
        "nodeTypeLabel": STANDARD_BOM_NODE_TYPE_LABELS.get(node.node_type, node.node_type),
        "quantity": decimal_quantity_to_text(node.quantity),
        "sortOrder": node.sort_order,
        "remark": node.remark,
        "sourceFields": dict(node.source_payload or {}),
    }


def standard_bom_tree_state(bom):
    prefetched_nodes = getattr(bom, "_prefetched_objects_cache", {}).get("nodes")
    if prefetched_nodes is None:
        nodes = list(
            bom.nodes.select_related("material", "parent")
            .order_by("parent_id", "sort_order", "id")
        )
    else:
        nodes = list(prefetched_nodes)
    children_by_parent = {}
    for node in nodes:
        children_by_parent.setdefault(node.parent_id, []).append(node)
    for children in children_by_parent.values():
        children.sort(key=lambda node: (
            node.material.deleted_at is not None,
            node.sort_order,
            node.pk,
        ))
    return nodes, children_by_parent


def standard_bom_tree_rows(bom):
    nodes, children_by_parent = standard_bom_tree_state(bom)
    visited = set()
    tree = []
    stack = [
        (node, Decimal("1"), 0, [], tree)
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, parent_quantity, depth, path_names, destination = stack.pop()
        if node.pk in visited:
            continue
        visited.add(node.pk)
        total_quantity = parent_quantity * node.quantity
        path = [*path_names, node.material.material_name or node.material.material_code]
        child_nodes = children_by_parent.get(node.pk, [])
        data = standard_bom_node_base_payload(node)
        data.update({
            "depth": depth,
            "pathText": " / ".join(path),
            "extendedQuantity": decimal_quantity_to_text(total_quantity),
            "hasChildren": bool(child_nodes),
            "effectiveLeaf": not child_nodes,
            "children": [],
        })
        destination.append(data)
        for child in reversed(child_nodes):
            stack.append((child, total_quantity, depth + 1, path, data["children"]))
    return tree, nodes


def standard_bom_exploded_rows(bom):
    _nodes, children_by_parent = standard_bom_tree_state(bom)
    aggregated = {}
    order = []

    def add_leaf(node, quantity, path):
        material_id = node.material_id
        if material_id not in aggregated:
            payload = standard_bom_node_base_payload(node)
            payload.update({
                "quantity": "0",
                "occurrenceCount": 0,
                "paths": [],
            })
            aggregated[material_id] = {"payload": payload, "quantity": Decimal("0")}
            order.append(material_id)
        entry = aggregated[material_id]
        entry["quantity"] += quantity
        entry["payload"]["occurrenceCount"] += 1
        if len(entry["payload"]["paths"]) < 20:
            entry["payload"]["paths"].append(" / ".join(path))

    visited = set()
    stack = [
        (node, Decimal("1"), [])
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, parent_quantity, path_names = stack.pop()
        if node.pk in visited:
            continue
        visited.add(node.pk)
        quantity = parent_quantity * node.quantity
        path = [*path_names, node.material.material_name or node.material.material_code]
        children = children_by_parent.get(node.pk, [])
        if not children:
            add_leaf(node, quantity, path)
            continue
        for child in reversed(children):
            stack.append((child, quantity, path))
    rows = []
    for material_id in order:
        entry = aggregated[material_id]
        entry["payload"]["quantity"] = decimal_quantity_to_text(entry["quantity"])
        rows.append(entry["payload"])
    return rows


def standard_bom_to_dict(bom, *, request=None, include_structure=False):
    node_count = getattr(bom, "node_count", None)
    if node_count is None:
        node_count = bom.nodes.count()
    top_level_count = getattr(bom, "top_level_count", None)
    if top_level_count is None:
        top_level_count = bom.nodes.filter(parent__isnull=True).count()
    can_maintain = request is None or request_can_maintain_bom(request)
    data = {
        "id": bom.pk,
        "productId": bom.product_id,
        "remark": bom.remark,
        "nodeCount": node_count,
        "topLevelCount": top_level_count,
        "createdBy": bom.created_by_name or bom.created_by,
        "createdById": bom.created_by,
        "createdAt": bom.created_at.isoformat() if bom.created_at else "",
        "updatedBy": bom.updated_by_name or bom.updated_by or bom.created_by_name or bom.created_by,
        "updatedById": bom.updated_by,
        "updatedAt": bom.updated_at.isoformat() if bom.updated_at else "",
        "revision": item_revision(bom),
        "canEdit": bool(can_maintain),
    }
    if include_structure:
        tree_rows, _nodes = standard_bom_tree_rows(bom)
        data.update({
            "treeRows": tree_rows,
            "explodedRows": standard_bom_exploded_rows(bom),
        })
    return data


def normalize_standard_bom_node_rows(raw_nodes):
    if not isinstance(raw_nodes, list):
        raise ValueError("BOM结构格式错误")
    if len(raw_nodes) > STANDARD_BOM_MAX_NODES:
        raise ValueError(f"单个标准BOM最多{STANDARD_BOM_MAX_NODES}个节点")
    normalized = []
    by_client_id = {}
    for index, raw in enumerate(raw_nodes):
        if not isinstance(raw, dict):
            raise ValueError(f"第{index + 1}个BOM节点格式错误")
        client_id = bounded_text(raw.get("clientId") or raw.get("id") or f"row-{index + 1}", 80, "节点编号", required=True)
        if client_id in by_client_id:
            raise ValueError("BOM节点编号重复，请刷新后重试")
        parent_client_id = bounded_text(raw.get("parentClientId") or raw.get("parentId"), 80, "上级节点编号")
        try:
            material_id = int(raw.get("materialId"))
        except (TypeError, ValueError):
            raise ValueError(f"第{index + 1}个节点未选择有效物料") from None
        node_type = text(raw.get("nodeType")) or ProductArchiveStandardBomNode.NODE_PART
        if node_type not in STANDARD_BOM_NODE_TYPES:
            raise ValueError(f"第{index + 1}个节点类型无效")
        row = {
            "client_id": client_id,
            "parent_client_id": parent_client_id,
            "material_id": material_id,
            "material_revision": text(raw.get("materialRevision")),
            "node_type": node_type,
            "quantity": normalize_standard_bom_quantity(raw.get("quantity"), f"第{index + 1}个节点数量"),
            "sort_order": bounded_sort_order(raw.get("sortOrder"), index + 1, "节点顺序"),
            "remark": bounded_text(raw.get("remark"), 1000, "节点备注"),
            "source_model_fields": standard_bom_source_model_fields(raw.get("sourceFields")),
        }
        normalized.append(row)
        by_client_id[client_id] = row
    for row in normalized:
        parent_id = row["parent_client_id"]
        if parent_id and parent_id not in by_client_id:
            raise ValueError("BOM节点引用了不存在的上级")
        if parent_id and parent_id == row["client_id"]:
            raise ValueError("BOM节点不能把自己设为上级")
    children_by_parent = {}
    for row in normalized:
        children_by_parent.setdefault(row["parent_client_id"], []).append(row)
    roots = children_by_parent.get("", [])
    visited = set()
    stack = list(reversed(roots))
    while stack:
        row = stack.pop()
        client_id = row["client_id"]
        if client_id in visited:
            raise ValueError("BOM结构存在循环引用")
        visited.add(client_id)
        stack.extend(reversed(children_by_parent.get(client_id, [])))
    if len(visited) != len(normalized):
        raise ValueError("BOM结构存在循环或孤立节点")
    return normalized, children_by_parent


def validate_standard_bom_materials(node_rows, *, lock=False, allowed_deleted_material_ids=None):
    material_ids = sorted({row["material_id"] for row in node_rows})
    allowed_deleted_material_ids = set(allowed_deleted_material_ids or ())
    queryset = ProductArchiveBaseBomMaterial.objects.filter(pk__in=material_ids)
    if lock:
        queryset = queryset.select_for_update()
    materials = {item.pk: item for item in queryset.order_by("id")}
    for row in node_rows:
        material = materials.get(row["material_id"])
        if material is None:
            raise ValueError("BOM中存在不存在的物料")
        if material.deleted_at is not None and material.pk not in allowed_deleted_material_ids:
            raise ValueError("不能向BOM新增已进入回收站的物料")
        if not row["material_revision"]:
            raise ValueError(f"物料「{material.material_name or material.material_code}」缺少修订号")
        if row["material_revision"] != item_revision(material):
            raise RuntimeError("BOM物料已被其他用户更新，请刷新后重试")
    return materials


def replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials):
    bom.nodes.all().delete()
    created_by_client_id = {}
    pending_parents = [("", None)]
    while pending_parents:
        parent_client_id, parent = pending_parents.pop()
        rows = sorted(
            children_by_parent.get(parent_client_id, []),
            key=lambda row: (
                materials[row["material_id"]].deleted_at is not None,
                row["sort_order"],
                row["client_id"],
            ),
        )
        created_children = []
        for index, row in enumerate(rows):
            node = ProductArchiveStandardBomNode.objects.create(
                bom=bom,
                parent=parent,
                material=materials[row["material_id"]],
                node_type=row["node_type"],
                quantity=row["quantity"],
                sort_order=index + 1,
                remark=row["remark"],
                **row.get("source_model_fields", {}),
            )
            created_by_client_id[row["client_id"]] = node
            created_children.append((row["client_id"], node))
        pending_parents.extend(reversed(created_children))
    return created_by_client_id


def standard_bom_product_for_request(request, product_id, *, edit=False):
    denied = bom_permission(request, edit=edit)
    if denied is not None:
        return None, denied
    raw_product_id = text(product_id)
    if not raw_product_id:
        return None, bad_request("productId 必填")
    normalized_product_id = product_id_int(raw_product_id)
    if normalized_product_id is None:
        return None, bad_request("productId 必须是正整数")
    product = ProductArchiveProduct.objects.filter(pk=normalized_product_id, deleted_at__isnull=True).first()
    if product is None:
        return None, bad_request("产品不存在或已删除", status=404)
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return None, denied
    return product, None


def standard_bom_product_payload(product, request):
    return product_directory_to_dict(
        product,
        field_permissions=product_field_permissions_for_item(request, product),
    )


def normalize_base_bom_material_payload(payload, *, partial=False):
    fields = {}
    definitions = (
        ("materialCode", "material_code", 128, "物料代码", True),
        ("drawingNumber", "drawing_number", 128, "图号", False),
        ("materialName", "material_name", 255, "物料名称", True),
        ("materialSpec", "material_spec", 500, "物料规格", False),
        ("unit", "unit", 32, "单位", False),
        ("newMaterialCode", "new_material_code", 128, "物料新代码（新BOM系统）", False),
        ("materialFullName", "material_full_name", 255, "物料全称", False),
        ("materialShortName", "material_short_name", 255, "物料简称", False),
        ("materialMaterial", "material_material", 255, "材料", False),
        ("subjectLevelOne", "subject_level_one", 128, "一级科目", False),
        ("subjectLevelTwo", "subject_level_two", 128, "二级科目", False),
        ("subjectLevelThree", "subject_level_three", 128, "三级科目", False),
        ("remark", "remark", 5000, "备注", False),
    )
    for payload_key, model_key, max_length, label, required in definitions:
        if partial and payload_key not in payload:
            continue
        value = bounded_text(payload.get(payload_key), max_length, label, required=required)
        if payload_key in {"materialCode", "drawingNumber", "newMaterialCode"}:
            value = value.upper()
        fields[model_key] = value or None if payload_key == "drawingNumber" else value
    for payload_key, model_key, label in (
        ("netWeight", "net_weight", "净重"),
        ("grossWeight", "gross_weight", "毛重"),
        ("timedWorkHours", "timed_work_hours", "计时工时（时）"),
        ("timedWorkPrice", "timed_work_price", "计时工价（元）"),
        ("pieceWorkHours", "piece_work_hours", "计件工时（时）"),
        ("pieceWorkPrice", "piece_work_price", "计件工价（元）"),
        ("partCycleDays", "part_cycle_days", "零件周期（天）"),
        ("processingTimeHours", "processing_time_hours", "加工时间（小时）"),
    ):
        if partial and payload_key not in payload:
            continue
        value = payload.get(payload_key)
        fields[model_key] = normalize_base_bom_decimal(str(value) if value is not None else None, label)
    choice_definitions = (
        ("materialCategory", "material_category", BASE_BOM_MATERIAL_CATEGORY_OPTIONS, "物料分类", False, ""),
        ("supplyType", "supply_type", BASE_BOM_SUPPLY_TYPE_OPTIONS, "来源类型", False, ""),
    )
    for payload_key, model_key, options, label, required, default in choice_definitions:
        if partial and payload_key not in payload:
            continue
        fields[model_key] = normalize_base_bom_choice(
            payload.get(payload_key),
            options,
            label,
            required=required,
            default=default,
        )
    if not partial or "workshopProcess" in payload:
        fields["workshop_process"] = normalize_base_bom_workshop_processes(payload.get("workshopProcess"))
    if not partial:
        fields["material_status"] = "启用"
    return fields


def base_bom_request_creator(request):
    user_id = bounded_text(request_user_id(request), 64, "创建人编号")
    user_name = bounded_text(getattr(request, "auth_user_name", ""), 128, "创建人")
    return user_id, user_name or user_id


def bom_permission(request, *, edit=False):
    allowed = request_can_maintain_bom(request) if edit else request_can_view_bom(request)
    if allowed:
        return None
    message = "当前无BOM维护权限" if edit else "当前无BOM查看权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def xlsx_column_name(index):
    value = int(index)
    result = ""
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result or "A"


def xlsx_inline_cell(row_index, column_index, value):
    cell_ref = f"{xlsx_column_name(column_index)}{row_index}"
    content = xml_escape(text(value))
    return f'<c r="{cell_ref}" t="inlineStr"><is><t>{content}</t></is></c>'


def xlsx_sheet_xml(rows, *, data_validations=""):
    sheet_rows = []
    for row_index, row in enumerate(rows, start=1):
        cells = [
            xlsx_inline_cell(row_index, column_index, value)
            for column_index, value in enumerate(row, start=1)
            if text(value)
        ]
        if cells:
            sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        f'{data_validations}'
        '</worksheet>'
    )


def base_bom_import_template_xlsx():
    headers = [label for _key, label in BASE_BOM_IMPORT_COLUMNS]
    option_rows = [
        ("物料分类", "来源类型"),
        ("组件", "自制"),
        ("零件", "外购"),
        ("原材料", "委外"),
    ]
    validations = (
        '<dataValidations count="2">'
        '<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
        'errorTitle="选项错误" error="请从模板列出的选项中选择" sqref="D2:D1001">'
        "<formula1>'选项说明'!$A$2:$A$4</formula1>"
        '</dataValidation>'
        '<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
        'errorTitle="选项错误" error="请从模板列出的选项中选择" sqref="E2:E1001">'
        "<formula1>'选项说明'!$B$2:$B$4</formula1>"
        '</dataValidation>'
        '</dataValidations>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ))
        package.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'
        ))
        package.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets>'
            '<sheet name="导入模板" sheetId="1" r:id="rId1"/>'
            '<sheet name="选项说明" sheetId="2" r:id="rId2"/>'
            '</sheets>'
            '</workbook>'
        ))
        package.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            '</Relationships>'
        ))
        package.writestr("xl/worksheets/sheet1.xml", xlsx_sheet_xml([headers], data_validations=validations))
        package.writestr("xl/worksheets/sheet2.xml", xlsx_sheet_xml(option_rows))
    return buffer.getvalue()


@csrf_exempt
def base_bom_import_template(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    filename = "产品BOM导入模板.xlsx"
    response = HttpResponse(
        base_bom_import_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f"attachment; filename=base-bom-import-template.xlsx; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@csrf_exempt
def base_bom_materials(request):
    if request.method == "GET":
        denied = bom_permission(request)
        if denied is not None:
            return denied
        try:
            page = max(1, int(request.GET.get("page") or 1))
            page_size = max(1, min(100, int(request.GET.get("pageSize") or 20)))
        except (TypeError, ValueError):
            return bad_request("分页参数无效")

        deleted = truthy_query_param(request.GET.get("deleted"))
        queryset = ProductArchiveBaseBomMaterial.objects.filter(deleted_at__isnull=not deleted)
        keyword = text(request.GET.get("q"))[:255]
        if keyword:
            process_ids = [
                pk
                for pk, processes in queryset.values_list("pk", "workshop_process").iterator()
                if keyword.casefold() in base_bom_workshop_process_text(processes).casefold()
            ]
            queryset = queryset.filter(
                Q(material_code__icontains=keyword)
                | Q(drawing_number__icontains=keyword)
                | Q(material_name__icontains=keyword)
                | Q(material_spec__icontains=keyword)
                | Q(new_material_code__icontains=keyword)
                | Q(material_full_name__icontains=keyword)
                | Q(material_short_name__icontains=keyword)
                | Q(material_material__icontains=keyword)
                | Q(unit__icontains=keyword)
                | Q(material_category__icontains=keyword)
                | Q(supply_type__icontains=keyword)
                | Q(subject_level_one__icontains=keyword)
                | Q(subject_level_two__icontains=keyword)
                | Q(subject_level_three__icontains=keyword)
                | Q(material_status__icontains=keyword)
                | Q(remark__icontains=keyword)
                | Q(created_by_name__icontains=keyword)
                | Q(created_by__icontains=keyword)
                | Q(pk__in=process_ids)
            )
        material_text = text(request.GET.get("materialText"))[:500]
        if material_text:
            queryset = queryset.filter(
                Q(material_name__icontains=material_text)
                | Q(material_spec__icontains=material_text)
            )
        for query_key, field_name in (
            ("materialCode", "material_code"),
            ("materialName", "material_name"),
            ("materialSpec", "material_spec"),
            ("subjectLevelOne", "subject_level_one"),
            ("subjectLevelTwo", "subject_level_two"),
            ("subjectLevelThree", "subject_level_three"),
            ("remark", "remark"),
        ):
            value = text(request.GET.get(query_key))[:500]
            if value:
                queryset = queryset.filter(**{f"{field_name}__icontains": value})
        for query_key, field_name, options, label in (
            ("materialCategory", "material_category", BASE_BOM_MATERIAL_CATEGORY_OPTIONS, "物料分类"),
            ("supplyType", "supply_type", BASE_BOM_SUPPLY_TYPE_OPTIONS, "来源类型"),
        ):
            value = text(request.GET.get(query_key))
            if value:
                try:
                    normalized_value = normalize_base_bom_choice(value, options, label, required=True)
                except ValueError as exc:
                    return bad_request(str(exc))
                queryset = queryset.filter(**{field_name: normalized_value})
        workshop_process = text(request.GET.get("workshopProcess"))
        if workshop_process:
            try:
                normalized_process = normalize_base_bom_workshop_processes([workshop_process])[0]
            except (IndexError, ValueError) as exc:
                return bad_request(str(exc) or "车间工艺筛选无效")
            if connection.features.supports_json_field_contains:
                queryset = queryset.filter(workshop_process__contains=[normalized_process])
            else:
                process_ids = [
                    pk
                    for pk, processes in queryset.values_list("pk", "workshop_process").iterator()
                    if normalized_process in normalize_base_bom_workshop_processes(processes)
                ]
                queryset = queryset.filter(pk__in=process_ids)
        requested_status = text(request.GET.get("materialStatus"))
        if requested_status:
            try:
                requested_status = normalize_base_bom_choice(
                    requested_status,
                    BASE_BOM_STATUS_OPTIONS,
                    "启用状态",
                    required=True,
                )
            except ValueError as exc:
                return bad_request(str(exc))
            current_status = "废弃" if deleted else "启用"
            if requested_status != current_status:
                queryset = queryset.none()
        creator = text(request.GET.get("createdBy"))[:128]
        if creator:
            queryset = queryset.filter(Q(created_by_name__icontains=creator) | Q(created_by__icontains=creator))
        created_date = text(request.GET.get("createdDate"))
        if created_date:
            try:
                normalized_date = date_type.fromisoformat(created_date)
            except ValueError:
                return bad_request("创建日期格式无效")
            queryset = queryset.filter(created_at__date=normalized_date)

        total = queryset.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        rows = queryset[start:start + page_size]
        return json_response({
            "ok": True,
            "materialTimingFieldsSupported": True,
            "items": [base_bom_material_to_dict(item) for item in rows],
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
            "deleted": deleted,
        })

    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        fields = normalize_base_bom_material_payload(payload)
        if fields.get("net_weight") is not None and fields.get("gross_weight") is None:
            fields["gross_weight"] = default_base_bom_gross_weight(fields["net_weight"])
        if ProductArchiveBaseBomMaterial.objects.filter(material_code__iexact=fields["material_code"]).exists():
            return bad_request("物料代码已存在", status=409)
        if fields.get("drawing_number") and ProductArchiveBaseBomMaterial.objects.filter(drawing_number__iexact=fields["drawing_number"]).exists():
            return bad_request("图号已存在", status=409)
        creator_id, creator_name = base_bom_request_creator(request)
        item = ProductArchiveBaseBomMaterial(
            **fields,
            created_by=creator_id,
            created_by_name=creator_name,
            updated_by=creator_id,
            updated_by_name=creator_name,
        )
        apply_bom_confirmation_request(
            item,
            payload,
            creator_id,
            creator_name,
            partial=False,
        )
        item.save()
    except IntegrityError:
        return bad_request("物料代码或图号已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({"ok": True, "item": base_bom_material_to_dict(item)}, status=201)


@csrf_exempt
def base_bom_material_detail(request, pk):
    if request.method == "GET":
        denied = bom_permission(request)
        if denied is not None:
            return denied
        item = ProductArchiveBaseBomMaterial.objects.filter(pk=pk).first()
        if item is None:
            return bad_request("产品BOM物料不存在", status=404)
        return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})

    if request.method not in {"PATCH", "PUT", "DELETE"}:
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    changed = False
    try:
        with transaction.atomic():
            item = ProductArchiveBaseBomMaterial.objects.select_for_update().filter(pk=pk).first()
            if item is None:
                return bad_request("产品BOM物料不存在", status=404)
            conflict = required_revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            user_id, user_name = base_bom_request_creator(request)
            if request.method == "DELETE":
                update_fields = []
                if item.deleted_at is None:
                    item.deleted_at = timezone.now()
                    item.deleted_by = user_id
                    update_fields.extend(["deleted_at", "deleted_by"])
                if item.material_status != "废弃":
                    item.material_status = "废弃"
                    update_fields.append("material_status")
                if update_fields:
                    item.updated_by = user_id
                    item.updated_by_name = user_name
                    update_fields.extend(["updated_by", "updated_by_name", "updated_at"])
                    item.save(update_fields=update_fields)
                return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})
            if item.deleted_at is not None:
                return bad_request("请先恢复该物料后再编辑", status=409)
            now = timezone.now()
            expire_bom_confirmations(item, now)
            fields = normalize_base_bom_material_payload(payload, partial=True)
            confirmation_fields = apply_bom_confirmation_request(
                item,
                payload,
                user_id,
                user_name,
                now=now,
            )
            for field in confirmation_fields:
                fields[field] = getattr(item, field)
            net_weight_changed = (
                "net_weight" in fields
                and fields["net_weight"] != item.net_weight
            )
            gross_weight_override = (
                "gross_weight" in fields
                and fields["gross_weight"] is not None
                and fields["gross_weight"] != item.gross_weight
            )
            if net_weight_changed and not gross_weight_override:
                # Reset stale or blank gross weight; an explicit new value remains editable.
                fields["gross_weight"] = default_base_bom_gross_weight(fields["net_weight"])
            elif (
                "gross_weight" not in fields
                and item.net_weight is not None
                and item.gross_weight is None
            ):
                fields["gross_weight"] = default_base_bom_gross_weight(item.net_weight)
            protected_changes = changed_standard_bom_material_identity_labels(item, fields)
            if protected_changes and material_has_standard_bom_reference(item):
                return bad_request(
                    "该物料已用于标准BOM，"
                    f"{'、'.join(protected_changes)}不能直接修改，请新增物料并在BOM中替换",
                    status=409,
                )
            next_code = fields.get("material_code", item.material_code)
            if ProductArchiveBaseBomMaterial.objects.exclude(pk=pk).filter(material_code__iexact=next_code).exists():
                return bad_request("物料代码已存在", status=409)
            next_drawing_number = fields.get("drawing_number", item.drawing_number)
            if next_drawing_number and ProductArchiveBaseBomMaterial.objects.exclude(pk=pk).filter(drawing_number__iexact=next_drawing_number).exists():
                return bad_request("图号已存在", status=409)
            # apply_bom_confirmation_request updates the locked instance before
            # the common field comparison below. Keep its explicit change list
            # so confirmation-only edits are persisted as well.
            changed = bool(confirmation_fields) or any(
                getattr(item, key) != value
                for key, value in fields.items()
                if key not in confirmation_fields
            )
            if changed:
                for key, value in fields.items():
                    setattr(item, key, value)
                item.updated_by = user_id
                item.updated_by_name = user_name
                item.save()
    except IntegrityError:
        return bad_request("物料代码或图号已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "changed": changed,
        "item": base_bom_material_to_dict(item, include_related=True, request=request),
    })


@csrf_exempt
def base_bom_material_restore(request, pk):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    with transaction.atomic():
        item = ProductArchiveBaseBomMaterial.objects.select_for_update().filter(pk=pk).first()
        if item is None:
            return bad_request("产品BOM物料不存在", status=404)
        conflict = required_revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        update_fields = []
        if item.deleted_at is not None:
            user_id, user_name = base_bom_request_creator(request)
            item.deleted_at = None
            item.deleted_by = ""
            update_fields.extend(["deleted_at", "deleted_by"])
        if item.material_status != "启用":
            if not update_fields:
                user_id, user_name = base_bom_request_creator(request)
            item.material_status = "启用"
            update_fields.append("material_status")
        if update_fields:
            item.updated_by = user_id
            item.updated_by_name = user_name
            update_fields.extend(["updated_by", "updated_by_name", "updated_at"])
            item.save(update_fields=update_fields)
    return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})


def normalize_product_bom_material_ids(value):
    raw_items = value if isinstance(value, list) else []
    result = []
    seen = set()
    for raw_item in raw_items:
        try:
            item_id = int(raw_item)
        except (TypeError, ValueError):
            raise ValueError("BOM物料编号必须是数字")
        if item_id <= 0:
            raise ValueError("BOM物料编号无效")
        if item_id in seen:
            continue
        seen.add(item_id)
        result.append(item_id)
    return result


def normalize_product_bom_binding_items(payload):
    raw_items = payload.get("items")
    if isinstance(raw_items, list):
        result = []
        seen = set()
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                raise ValueError("BOM物料明细格式无效")
            try:
                material_id = int(raw_item.get("materialId") or raw_item.get("id") or raw_item.get("bomId"))
            except (TypeError, ValueError):
                raise ValueError("BOM物料编号必须是数字")
            if material_id <= 0:
                raise ValueError("BOM物料编号无效")
            if material_id in seen:
                continue
            seen.add(material_id)
            result.append({
                "material_id": material_id,
                "quantity": normalize_decimal_quantity(raw_item.get("quantity"), "BOM数量"),
            })
        return result
    material_ids = normalize_product_bom_material_ids(
        payload.get("materialIds")
        if isinstance(payload.get("materialIds"), list)
        else payload.get("bomIds")
    )
    return [{"material_id": item_id, "quantity": normalize_decimal_quantity(1, "BOM数量")} for item_id in material_ids]


def normalize_product_bom_combination_payload(payload):
    name = bounded_text(payload.get("name"), 128, "组合名称", required=True)
    remark = bounded_text(payload.get("remark"), 5000, "备注")
    bom_group_id = text(payload.get("bomGroupId") or payload.get("bom_group_id") or payload.get("groupId"))
    if bom_group_id:
        try:
            bom_group_id = str(int(bom_group_id))
        except (TypeError, ValueError):
            raise ValueError("BOM部门编号无效")
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("组合物料必填")
    result = []
    seen = set()
    for raw_item in raw_items[:200]:
        if not isinstance(raw_item, dict):
            raise ValueError("组合物料格式无效")
        try:
            material_id = int(raw_item.get("materialId") or raw_item.get("id") or 0)
        except (TypeError, ValueError):
            raise ValueError("组合物料编号必须是数字")
        if material_id <= 0:
            raise ValueError("组合物料编号无效")
        if material_id in seen:
            continue
        seen.add(material_id)
        result.append({
            "material_id": material_id,
            "quantity": normalize_decimal_quantity(raw_item.get("quantity"), "组合数量"),
        })
    if not result:
        raise ValueError("组合物料必填")
    return {"bom_group_id": bom_group_id, "name": name, "remark": remark, "items": result}


def resolve_product_bom_group_for_combination(request, bom_group_id):
    accessible_groups = accessible_bom_groups_for_request(request)
    if bom_group_id:
        group = ProductArchiveBomGroup.objects.filter(pk=bom_group_id).first()
        if group is None:
            return None, bad_request("BOM部门不存在，请刷新后重试", status=404)
        if request_is_product_archive_admin(request) or any(item.pk == group.pk for item in accessible_groups):
            return group, None
        return None, json_response({
            "ok": False,
            "error": "当前账号不能维护该BOM部门的组合",
            "message": "当前账号不能维护该BOM部门的组合",
        }, status=403)
    if len(accessible_groups) == 1:
        return accessible_groups[0], None
    if accessible_groups:
        return None, bad_request("请选择BOM部门")
    return None, json_response({
        "ok": False,
        "error": "当前账号未分配可维护的BOM部门",
        "message": "当前账号未分配可维护的BOM部门",
    }, status=403)


def require_product_bom_combination_permission(request, combination):
    if request_can_edit_bom_combination(request, combination):
        return None
    return json_response({
        "ok": False,
        "error": "当前账号不能维护该BOM部门的组合",
        "message": "当前账号不能维护该BOM部门的组合",
    }, status=403)


BASE_BOM_IMPORT_MAX_ROWS = 1000
BASE_BOM_IMPORT_MAX_SIZE = 5 * 1024 * 1024
BASE_BOM_IMPORT_CLEAR_MARKER = "[清空]"
BASE_BOM_IMPORT_MODE_BIND_ONLY = "bindOnly"
BASE_BOM_IMPORT_MODE_UPDATE_EXISTING = "updateExisting"
BASE_BOM_IMPORT_COLUMNS = (
    ("materialCode", "物料代码"),
    ("materialName", "物料名称"),
    ("materialSpec", "物料规格"),
    ("materialCategory", "物料分类"),
    ("supplyType", "来源类型"),
    ("subjectLevelOne", "一级科目"),
    ("subjectLevelTwo", "二级科目"),
    ("subjectLevelThree", "三级科目"),
    ("quantity", "数量"),
    ("remark", "备注"),
)
BASE_BOM_IMPORT_HEADER_ALIASES = {
    "物料代码": "materialCode",
    "物料编码": "materialCode",
    "物料编号": "materialCode",
    "materialcode": "materialCode",
    "code": "materialCode",
    "物料名称": "materialName",
    "materialname": "materialName",
    "name": "materialName",
    "物料规格": "materialSpec",
    "规格": "materialSpec",
    "materialspec": "materialSpec",
    "spec": "materialSpec",
    "物料分类": "materialCategory",
    "分类": "materialCategory",
    "materialcategory": "materialCategory",
    "来源类型": "supplyType",
    "来源": "supplyType",
    "供货类型": "supplyType",
    "supplytype": "supplyType",
    "一级科目": "subjectLevelOne",
    "subjectlevelone": "subjectLevelOne",
    "二级科目": "subjectLevelTwo",
    "subjectleveltwo": "subjectLevelTwo",
    "三级科目": "subjectLevelThree",
    "subjectlevelthree": "subjectLevelThree",
    "启用状态": "materialStatus",
    "状态": "materialStatus",
    "materialstatus": "materialStatus",
    "status": "materialStatus",
    "数量": "quantity",
    "用量": "quantity",
    "bom数量": "quantity",
    "quantity": "quantity",
    "qty": "quantity",
    "备注": "remark",
    "remark": "remark",
    "note": "remark",
}

BASE_BOM_IMPORT_TEXT_FIELD_DEFINITIONS = (
    ("materialName", "material_name", 255, "物料名称", True),
    ("materialSpec", "material_spec", 500, "物料规格", False),
    ("subjectLevelOne", "subject_level_one", 128, "一级科目", False),
    ("subjectLevelTwo", "subject_level_two", 128, "二级科目", False),
    ("subjectLevelThree", "subject_level_three", 128, "三级科目", False),
    ("remark", "remark", 5000, "备注", False),
)
BASE_BOM_IMPORT_CHOICE_FIELD_DEFINITIONS = (
    ("materialCategory", "material_category", BASE_BOM_MATERIAL_CATEGORY_OPTIONS, "物料分类", False, ""),
    ("supplyType", "supply_type", BASE_BOM_SUPPLY_TYPE_OPTIONS, "来源类型", False, ""),
)
BASE_BOM_IMPORT_FIELD_LABELS = {
    "material_code": "物料代码",
    "material_status": "启用状态",
    "quantity": "数量",
    **{model_key: label for _payload_key, model_key, _max_length, label, _required in BASE_BOM_IMPORT_TEXT_FIELD_DEFINITIONS},
    **{model_key: label for _payload_key, model_key, _options, label, _required, _default in BASE_BOM_IMPORT_CHOICE_FIELD_DEFINITIONS},
}


def normalize_base_bom_import_header(value):
    raw = re.sub(r"\s+", "", text(value)).lower()
    return BASE_BOM_IMPORT_HEADER_ALIASES.get(raw, "")


def base_bom_import_row_values_from_csv(uploaded):
    raw = uploaded.read()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            content = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            content = ""
    if not content:
        raise ValueError("CSV文件编码无法识别，请使用UTF-8或Excel另存为CSV")
    reader = csv.reader(io.StringIO(content))
    return [list(row) for row in reader]


def xlsx_column_index(cell_ref):
    letters = "".join(ch for ch in text(cell_ref) if ch.isalpha()).upper()
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return max(0, index - 1)


def xlsx_shared_strings(package):
    try:
        raw = package.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ElementTree.fromstring(raw)
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    result = []
    for item in root.findall(f"{namespace}si"):
        pieces = [node.text or "" for node in item.findall(f".//{namespace}t")]
        result.append("".join(pieces))
    return result


def base_bom_import_row_values_from_xlsx(uploaded):
    try:
        with zipfile.ZipFile(uploaded) as package:
            shared_strings = xlsx_shared_strings(package)
            try:
                sheet_raw = package.read("xl/worksheets/sheet1.xml")
            except KeyError:
                raise ValueError("Excel文件缺少第一个工作表") from None
    except zipfile.BadZipFile:
        raise ValueError("Excel文件格式无效")
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    root = ElementTree.fromstring(sheet_raw)
    rows = []
    for row_node in root.findall(f".//{namespace}sheetData/{namespace}row"):
        values_by_index = {}
        max_index = -1
        for cell in row_node.findall(f"{namespace}c"):
            index = xlsx_column_index(cell.attrib.get("r"))
            max_index = max(max_index, index)
            cell_type = cell.attrib.get("t")
            value_node = cell.find(f"{namespace}v")
            inline_node = cell.find(f"{namespace}is/{namespace}t")
            if cell_type == "s":
                try:
                    value = shared_strings[int(value_node.text or "0")]
                except (IndexError, TypeError, ValueError):
                    value = ""
            elif cell_type == "inlineStr":
                value = inline_node.text if inline_node is not None else ""
            else:
                value = value_node.text if value_node is not None else ""
            values_by_index[index] = text(value)
        if max_index >= 0:
            rows.append([values_by_index.get(index, "") for index in range(max_index + 1)])
    return rows


def xls_cell_text(cell, xlrd):
    cell_type = cell.ctype
    if cell_type in {xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR}:
        return ""
    if cell_type == xlrd.XL_CELL_BOOLEAN:
        return "1" if cell.value else "0"
    if cell_type == xlrd.XL_CELL_NUMBER:
        try:
            number = Decimal(str(cell.value))
        except (InvalidOperation, ValueError):
            return ""
        if not number.is_finite():
            return ""
        if number == number.to_integral_value():
            return str(int(number))
        return format(number, "f").rstrip("0").rstrip(".")
    return text(cell.value)


def base_bom_import_row_values_from_xls(uploaded):
    try:
        import xlrd
        from xlrd.biffh import XLRDError
    except ImportError:
        raise ValueError("服务器暂不支持XLS文件，请联系管理员安装XLS解析组件") from None

    uploaded.seek(0)
    raw = uploaded.read()
    try:
        workbook = xlrd.open_workbook(
            file_contents=raw,
            on_demand=False,
            ragged_rows=True,
        )
        if workbook.nsheets < 1:
            raise ValueError("Excel文件缺少第一个工作表")
        worksheet = workbook.sheet_by_index(0)
        rows = []
        for row_index in range(worksheet.nrows):
            # With ragged_rows enabled, old BIFF sheets may have fewer cells
            # on a row than worksheet.ncols. Reading the sheet-wide width
            # raises IndexError on otherwise valid .xls files.
            row_length = worksheet.row_len(row_index)
            values = [
                xls_cell_text(worksheet.cell(row_index, column_index), xlrd)
                for column_index in range(row_length)
            ]
            while values and not values[-1]:
                values.pop()
            if not any(values):
                continue
            rows.append(values)
            if len(rows) > STANDARD_BOM_MAX_NODES + 1:
                raise ValueError(f"单个BOM最多{STANDARD_BOM_MAX_NODES}个数据行")
        return rows
    except ValueError:
        raise
    except (XLRDError, IndexError, OSError, TypeError):
        raise ValueError("Excel文件格式无效") from None


def base_bom_import_rows_from_upload(uploaded):
    if uploaded is None:
        raise ValueError("请选择导入文件")
    if int(getattr(uploaded, "size", 0) or 0) > BASE_BOM_IMPORT_MAX_SIZE:
        raise ValueError("导入文件不能超过5MB")
    suffix = Path(str(uploaded.name or "")).suffix.lower()
    if suffix == ".csv":
        raw_rows = base_bom_import_row_values_from_csv(uploaded)
    elif suffix == ".xls":
        raw_rows = base_bom_import_row_values_from_xls(uploaded)
    elif suffix == ".xlsx":
        raw_rows = base_bom_import_row_values_from_xlsx(uploaded)
    else:
        raise ValueError("仅支持CSV、XLS或XLSX文件")
    header = None
    data_rows = []
    for raw_index, raw_row in enumerate(raw_rows, start=1):
        normalized = [text(cell) for cell in raw_row]
        if not any(normalized):
            continue
        if header is None:
            header = [normalize_base_bom_import_header(cell) for cell in normalized]
            if not any(header):
                raise ValueError("未识别导入模板表头")
            continue
        row = {}
        for index, key in enumerate(header):
            if key:
                row[key] = normalized[index] if index < len(normalized) else ""
        if any(text(row.get(key)) for key, _label in BASE_BOM_IMPORT_COLUMNS):
            row["__rowNumber"] = raw_index
            data_rows.append(row)
    if header is None:
        raise ValueError("导入文件为空")
    if not data_rows:
        raise ValueError("导入文件没有有效数据")
    if len(data_rows) > BASE_BOM_IMPORT_MAX_ROWS:
        raise ValueError(f"每次最多导入{BASE_BOM_IMPORT_MAX_ROWS}行")
    return data_rows


def normalize_base_bom_import_mode(value):
    raw = text(value)
    if raw in {BASE_BOM_IMPORT_MODE_BIND_ONLY, BASE_BOM_IMPORT_MODE_UPDATE_EXISTING}:
        return raw
    return BASE_BOM_IMPORT_MODE_BIND_ONLY


def base_bom_import_model_value(item, field):
    if item is None:
        return ""
    return text(getattr(item, field, ""))


def base_bom_import_change_dict(field, before, after, *, source="import"):
    return {
        "field": field,
        "label": BASE_BOM_IMPORT_FIELD_LABELS.get(field, field),
        "before": before,
        "after": after,
        "source": source,
    }


def base_bom_import_normalize_code(row, errors):
    raw_code = text(row.get("materialCode"))
    if raw_code == BASE_BOM_IMPORT_CLEAR_MARKER:
        errors.append("物料代码不能清空")
        return ""
    try:
        return bounded_text(raw_code, 128, "物料代码", required=True).upper()
    except ValueError as exc:
        errors.append(str(exc))
        return raw_code.upper()


def base_bom_import_quantity(row, errors):
    raw_value = text(row.get("quantity"))
    if raw_value == BASE_BOM_IMPORT_CLEAR_MARKER:
        errors.append("数量不能清空")
        return normalize_decimal_quantity(1, "数量")
    try:
        return normalize_decimal_quantity(raw_value, "数量")
    except ValueError as exc:
        errors.append(str(exc))
        return normalize_decimal_quantity(1, "数量")


def base_bom_import_create_fields(row, material_code, errors):
    fields = {"material_code": material_code}
    for payload_key, model_key, max_length, label, required in BASE_BOM_IMPORT_TEXT_FIELD_DEFINITIONS:
        raw_value = text(row.get(payload_key))
        if raw_value == BASE_BOM_IMPORT_CLEAR_MARKER:
            if required:
                errors.append(f"{label}不能清空")
                raw_value = ""
            else:
                raw_value = ""
        try:
            fields[model_key] = bounded_text(raw_value, max_length, label, required=required)
        except ValueError as exc:
            errors.append(str(exc))
            fields[model_key] = raw_value[:max_length]
    for payload_key, model_key, options, label, required, default in BASE_BOM_IMPORT_CHOICE_FIELD_DEFINITIONS:
        raw_value = text(row.get(payload_key))
        if raw_value == BASE_BOM_IMPORT_CLEAR_MARKER:
            if required:
                errors.append(f"{label}不能清空")
            fields[model_key] = ""
            continue
        try:
            fields[model_key] = normalize_base_bom_choice(
                raw_value,
                options,
                label,
                required=required,
                default=default,
            )
        except ValueError as exc:
            errors.append(str(exc))
            fields[model_key] = raw_value
    fields["material_status"] = "启用"
    return fields


def base_bom_import_update_fields(row, existing, errors):
    fields = {"material_code": text(existing.material_code)}
    changes = []
    preserved = []
    for payload_key, model_key, max_length, label, required in BASE_BOM_IMPORT_TEXT_FIELD_DEFINITIONS:
        raw_value = text(row.get(payload_key))
        before = base_bom_import_model_value(existing, model_key)
        if not raw_value:
            fields[model_key] = before
            preserved.append(base_bom_import_change_dict(model_key, before, before, source="blank"))
            continue
        if raw_value == BASE_BOM_IMPORT_CLEAR_MARKER:
            if required:
                errors.append(f"{label}不能清空")
                fields[model_key] = before
                continue
            value = ""
        else:
            try:
                value = bounded_text(raw_value, max_length, label, required=required)
            except ValueError as exc:
                errors.append(str(exc))
                value = before
        fields[model_key] = value
        if value != before:
            changes.append(base_bom_import_change_dict(model_key, before, value))
    for payload_key, model_key, options, label, required, default in BASE_BOM_IMPORT_CHOICE_FIELD_DEFINITIONS:
        raw_value = text(row.get(payload_key))
        before = base_bom_import_model_value(existing, model_key)
        if not raw_value:
            fields[model_key] = before
            preserved.append(base_bom_import_change_dict(model_key, before, before, source="blank"))
            continue
        if raw_value == BASE_BOM_IMPORT_CLEAR_MARKER:
            if required:
                errors.append(f"{label}不能清空")
                fields[model_key] = before
                continue
            value = ""
        else:
            try:
                value = normalize_base_bom_choice(raw_value, options, label, required=required, default=default)
            except ValueError as exc:
                errors.append(str(exc))
                value = before
        fields[model_key] = value
        if value != before:
            changes.append(base_bom_import_change_dict(model_key, before, value))
    before_status = base_bom_import_model_value(existing, "material_status")
    fields["material_status"] = "启用"
    if before_status != "启用":
        changes.append(base_bom_import_change_dict("material_status", before_status, "启用", source="auto"))
    return fields, changes, preserved


def base_bom_import_row_payload(row):
    return {key: text(row.get(key)) for key, _label in BASE_BOM_IMPORT_COLUMNS}


def base_bom_import_material_summary(fields):
    return {
        "materialCode": text(fields.get("material_code")),
        "materialName": text(fields.get("material_name")),
        "materialSpec": text(fields.get("material_spec")),
        "materialCategory": text(fields.get("material_category")),
        "supplyType": text(fields.get("supply_type")),
        "subjectLevelOne": text(fields.get("subject_level_one")),
        "subjectLevelTwo": text(fields.get("subject_level_two")),
        "subjectLevelThree": text(fields.get("subject_level_three")),
        "materialStatus": text(fields.get("material_status")),
        "remark": text(fields.get("remark")),
    }


def base_bom_import_existing_query(codes, *, lock=False):
    query = Q()
    for code in codes:
        query |= Q(material_code__iexact=code)
    if not query:
        return ProductArchiveBaseBomMaterial.objects.none()
    queryset = ProductArchiveBaseBomMaterial.objects.filter(query)
    return queryset.select_for_update() if lock else queryset


@csrf_exempt
def base_bom_import(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    message = "该导入接口已停用，请使用产品BOM页面的结构导入"
    return json_response({
        "ok": False,
        "code": "PRODUCT_BOM_IS_SINGLE_SOURCE",
        "error": message,
        "message": message,
    }, status=409)


def standard_bom_import_rows_from_upload(uploaded):
    if uploaded is None:
        raise ValueError("请选择导入文件")
    if int(getattr(uploaded, "size", 0) or 0) > STANDARD_BOM_IMPORT_MAX_SIZE:
        raise ValueError("导入文件不能超过5MB")
    suffix = Path(str(uploaded.name or "")).suffix.lower()
    if suffix == ".xls":
        raw_rows = base_bom_import_row_values_from_xls(uploaded)
    elif suffix == ".xlsx":
        try:
            with zipfile.ZipFile(uploaded) as package:
                members = package.infolist()
                if len(members) > 100 or sum(member.file_size for member in members) > 25 * 1024 * 1024:
                    raise ValueError("Excel解压后的内容过大")
        except zipfile.BadZipFile:
            raise ValueError("Excel文件格式无效") from None
        uploaded.seek(0)
        raw_rows = base_bom_import_row_values_from_xlsx(uploaded)
    else:
        raise ValueError("标准BOM结构导入仅支持XLS或XLSX文件")
    header = None
    header_row_number = 0
    header_indexes = {}
    data_rows = []
    for raw_index, raw_row in enumerate(raw_rows, start=1):
        normalized = [text(cell) for cell in raw_row]
        if not any(normalized):
            continue
        if header is None:
            header = [STANDARD_BOM_IMPORT_LABEL_ALIASES.get(label, label) for label in normalized]
            header_row_number = raw_index
            duplicates = [
                label
                for label, count in Counter(header).items()
                if label in STANDARD_BOM_IMPORT_HEADER_LABEL_SET and count > 1
            ]
            if duplicates:
                raise ValueError(f"导入表头存在重复列：{'、'.join(duplicates)}")
            header_indexes = {label: index for index, label in enumerate(header) if label}
            combined_name_spec = "物料名称 / 规格" in header_indexes
            missing = [
                label
                for label in STANDARD_BOM_IMPORT_LABELS
                if label not in header_indexes
                and not (combined_name_spec and label in {"物料名称", "物料规格"})
                and label != "备注"
            ]
            if missing:
                raise ValueError(f"导入表缺少字段：{'、'.join(missing)}")
            continue
        source_fields = {
            label: normalized[index] if index < len(normalized) else ""
            for label, index in header_indexes.items()
            if label in STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET
        }
        combined_index = header_indexes.get("物料名称 / 规格")
        if combined_index is not None:
            combined = normalized[combined_index] if combined_index < len(normalized) else ""
            full_name = text(source_fields.get("物料全称"))
            if full_name and combined == full_name:
                source_fields["物料名称"] = full_name
                source_fields["物料规格"] = ""
            elif full_name and combined.startswith(f"{full_name} / "):
                source_fields["物料名称"] = full_name
                source_fields["物料规格"] = combined[len(full_name) + 3:]
            else:
                name, separator, material_spec = combined.partition(" / ")
                source_fields["物料名称"] = full_name or name
                source_fields["物料规格"] = material_spec if separator else ""
        if any(text(value) for value in source_fields.values()):
            data_rows.append({"row_number": raw_index, "source_fields": source_fields})
    if header is None:
        raise ValueError("导入文件为空")
    if not data_rows:
        raise ValueError(f"表头位于第{header_row_number}行，但没有可导入的数据")
    if len(data_rows) > STANDARD_BOM_MAX_NODES:
        raise ValueError(f"单个标准BOM最多{STANDARD_BOM_MAX_NODES}个节点")

    stack_by_depth = {}
    sibling_counts = Counter()
    previous_depth = 0
    for index, row in enumerate(data_rows, start=1):
        source_fields = row["source_fields"]
        errors = []
        material_errors = []
        level = text(source_fields.get("层次"))
        match = re.fullmatch(r"(\.+)(\d+)", level)
        depth = len(match.group(1)) if match else 0
        if not match:
            errors.append("层次必须使用.1、..2、...3格式")
        elif int(match.group(2)) != depth:
            errors.append("层次数值必须和前面的点号数量一致")
        if depth and depth > previous_depth + 1:
            errors.append("层级不能跨级，必须先出现直属上级")
        if index == 1 and depth != 1:
            errors.append("第一条数据必须从.1开始")
        parent = stack_by_depth.get(depth - 1) if depth > 1 else None
        if depth > 1 and parent is None:
            errors.append("当前层级找不到直属上级")
        if depth:
            for stale_depth in [item for item in stack_by_depth if item >= depth]:
                stack_by_depth.pop(stale_depth, None)
            stack_by_depth[depth] = row
            previous_depth = depth

        client_id = f"import-row-{row['row_number']}"
        parent_client_id = parent.get("client_id", "") if parent else ""
        sibling_counts[parent_client_id] += 1
        material_code = text(source_fields.get("物料代码")).upper()
        material_name = text(source_fields.get("物料名称"))
        try:
            material_code = bounded_text(material_code, 128, "物料代码", required=True).upper()
        except ValueError as exc:
            errors.append(str(exc))
        try:
            material_name = bounded_text(material_name, 255, "物料名称")
        except ValueError as exc:
            material_errors.append(str(exc))
        try:
            material_spec = bounded_text(source_fields.get("物料规格"), 500, "物料规格")
            material_category = bounded_text(source_fields.get("物料分类"), 16, "物料分类")
            supply_type = bounded_text(source_fields.get("来源类型"), 16, "来源类型")
            unit = bounded_text(source_fields.get("单位"), 32, "单位")
            workshop_process = normalize_base_bom_workshop_processes(source_fields.get("车间工艺"))
            if material_category and material_category not in BASE_BOM_MATERIAL_CATEGORY_OPTIONS:
                raise ValueError(f"物料分类必须是{'、'.join(BASE_BOM_MATERIAL_CATEGORY_OPTIONS)}")
            if supply_type and supply_type not in BASE_BOM_SUPPLY_TYPE_OPTIONS:
                raise ValueError(f"来源类型必须是{'、'.join(BASE_BOM_SUPPLY_TYPE_OPTIONS)}")
        except ValueError as exc:
            material_errors.append(str(exc))
            material_spec = text(source_fields.get("物料规格"))[:500]
            material_category = text(source_fields.get("物料分类"))[:16]
            supply_type = text(source_fields.get("来源类型"))[:16]
            unit = text(source_fields.get("单位"))[:32]
            workshop_process = []
        try:
            quantity = normalize_standard_bom_quantity(
                source_fields.get("基本数量"),
                f"第{row['row_number']}行基本数量",
            )
        except ValueError as exc:
            errors.append(str(exc))
            quantity = Decimal("1.000000")
        material_extended_fields = {}
        for field, label, max_length, uppercase in STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS:
            try:
                value = bounded_text(source_fields.get(label), max_length, label)
                material_extended_fields[field] = value.upper() if uppercase else value
            except ValueError as exc:
                material_errors.append(str(exc))
                material_extended_fields[field] = text(source_fields.get(label))[:max_length]
        for field, label in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS:
            try:
                material_extended_fields[field] = normalize_base_bom_decimal(
                    source_fields.get(label),
                    label,
                )
            except ValueError as exc:
                material_errors.append(str(exc))
                material_extended_fields[field] = None
        ancestor_material_codes = set(parent.get("ancestor_material_codes", ())) if parent else set()
        if parent and parent.get("material_code"):
            ancestor_material_codes.add(parent["material_code"])
        if material_code and material_code in ancestor_material_codes:
            errors.append("同一物料不能出现在自己的下级层级中")
        node_source_fields = {
            label: source_fields.get(label, "")
            for label in ("层次", "物料代码", "基本数量", "备注")
            if label in source_fields
        }
        try:
            source_model_fields = standard_bom_source_model_fields(node_source_fields)
        except ValueError as exc:
            errors.append(str(exc))
            source_model_fields = {}
        row.update({
            "client_id": client_id,
            "parent_client_id": parent_client_id,
            "depth": depth,
            "sort_order": sibling_counts[parent_client_id],
            "material_code": material_code,
            "material_name": material_name,
            "material_spec": material_spec,
            "material_category": material_category,
            "unit": unit,
            "supply_type": supply_type,
            "workshop_process": workshop_process,
            "material_status": "启用",
            "quantity": quantity,
            "remark": text(source_fields.get("备注"))[:5000],
            "ancestor_material_codes": tuple(sorted(ancestor_material_codes)),
            "source_model_fields": source_model_fields,
            "errors": errors,
            "material_errors": material_errors,
            **material_extended_fields,
        })
    return data_rows


def standard_bom_export_source_fields(node, depth, cumulative_quantity):
    material = node.material
    return {
        "层次": f"{'.' * depth}{depth}",
        "物料代码": material.material_code,
        "物料名称": material.material_name,
        "物料规格": material.material_spec,
        "物料分类": material.material_category,
        "来源类型": material.supply_type,
        "一级科目": material.subject_level_one,
        "二级科目": material.subject_level_two,
        "三级科目": material.subject_level_three,
        "单位": material.unit,
        "基本数量": decimal_quantity_to_text(node.quantity),
        "合计数量": decimal_quantity_to_text(cumulative_quantity),
        "车间工艺": base_bom_workshop_process_text(material.workshop_process),
        "备注": node.remark,
    }


def standard_bom_export_rows(bom):
    nodes, children_by_parent = standard_bom_tree_state(bom)
    rows = []
    visited = set()
    stack = [
        (node, 1, Decimal("1"))
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, depth, parent_quantity = stack.pop()
        if node.pk in visited:
            raise ValueError("标准BOM层级存在循环，无法导出")
        visited.add(node.pk)
        cumulative_quantity = parent_quantity * node.quantity
        source_fields = standard_bom_export_source_fields(node, depth, cumulative_quantity)
        rows.append([source_fields[label] for label in STANDARD_BOM_EXPORT_LABELS])
        for child in reversed(children_by_parent.get(node.pk, [])):
            stack.append((child, depth + 1, cumulative_quantity))
    if len(visited) != len(nodes):
        raise ValueError("标准BOM存在无法定位上级的节点，无法导出")
    return rows


def standard_bom_export_xlsx(product, bom):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
    from openpyxl.utils import get_column_letter

    headers = list(STANDARD_BOM_EXPORT_LABELS)
    rows = standard_bom_export_rows(bom)
    workbook = Workbook()
    workbook.properties.title = standard_bom_export_filename(product)[:-5]
    worksheet = workbook.active
    worksheet.title = "产品BOM"
    worksheet.freeze_panes = "B2"
    worksheet.sheet_view.showGridLines = False

    header_fill = PatternFill("solid", fgColor="DCE8F5")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F2937")
    value_font = Font(name="Microsoft YaHei", size=10, color="334155")
    border_side = Side(style="thin", color="D9E2EC")
    cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)

    for column_index, label in enumerate(headers, start=1):
        cell = worksheet.cell(row=1, column=column_index, value=label)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = cell_border
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.protection = Protection(locked=True)
        worksheet.column_dimensions[get_column_letter(column_index)].width = STANDARD_BOM_EXPORT_COLUMN_WIDTHS.get(label, 16)
    worksheet.row_dimensions[1].height = 28

    for row_index, values in enumerate(rows, start=2):
        worksheet.row_dimensions[row_index].height = 22
        for column_index, (label, value) in enumerate(zip(headers, values), start=1):
            cell = worksheet.cell(row=row_index, column=column_index, value=text(value))
            cell.data_type = "s"
            cell.number_format = "@"
            cell.font = value_font
            cell.border = cell_border
            cell.alignment = Alignment(
                horizontal="center" if label in {"层次", "物料代码", "物料分类", "来源类型", "单位", "基本数量", "合计数量", "车间工艺"} else "left",
                vertical="center",
            )
            cell.protection = Protection(locked=False)

    last_row = max(1, len(rows) + 1)
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{last_row}"
    worksheet.protection.sheet = False

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), len(rows)


def standard_bom_import_template_xlsx():
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.workbook.defined_name import DefinedName

    instruction_rows = (
        ("字段", "表头", "填写说明", "示例"),
        ("层次", "必须保留", "使用.1、..2、...3表示层级，第一行必须为.1", ".1"),
        ("物料名称", "必须保留", "仅新增物料时使用且必填；代码已存在时忽略", "桌腿组件"),
        ("物料代码", "必须保留", "填写物料代码", "MAT-001"),
        ("物料规格", "必须保留", "仅新增物料时使用；代码已存在时忽略", "1200*600"),
        ("物料分类", "必须保留", "仅新增物料时使用；从下拉选项中选择", "组件"),
        ("来源类型", "必须保留", "仅新增物料时使用；从下拉选项中选择", "自制"),
        ("一级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "组件"),
        ("二级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "自制组件"),
        ("三级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "钣金组件"),
        ("单位", "必须保留", "仅新增物料时使用；代码已存在时忽略", "件"),
        ("基本数量", "必须保留", "填写当前节点相对于直接上级的用量", "2"),
        ("合计数量", "可选", "系统自动计算；导入时忽略此列", "4"),
        ("车间工艺", "必须保留", "仅新增物料时使用；多个工艺按“ → ”分隔", "钣金下料 → 钣金折弯"),
        ("物料新代码（新BOM系统）", "可选", "仅新增物料时使用；代码已存在时忽略", "NBOM-001"),
        ("物料全称", "可选", "仅新增物料时使用；代码已存在时忽略", "讲台桌腿焊接组件"),
        ("物料简称", "可选", "仅新增物料时使用；代码已存在时忽略", "桌腿组件"),
        ("材料", "可选", "仅新增物料时使用；代码已存在时忽略", "Q235B"),
        ("净重", "可选", "仅新增物料时使用，填写非负数", "12.5"),
        ("毛重", "可选", "仅新增物料时使用，填写非负数", "13.2"),
        ("计时工时（时）", "可选", "仅新增物料时使用，填写非负数", "1.5"),
        ("计时工价（元）", "可选", "仅新增物料时使用，填写非负数", "35"),
        ("计件工时（时）", "可选", "仅新增物料时使用，填写非负数", "1.2"),
        ("计件工价（元）", "可选", "仅新增物料时使用，填写非负数", "28"),
        ("备注", "必须保留", "BOM节点备注，最多5000字", "用于桌腿组件"),
    )
    option_rows = (
        ("物料分类", "来源类型", "车间工艺"),
        ("组件", "自制", "钣金下料"),
        ("零件", "外购", "钣金折弯"),
        ("原材料", "委外", "钣金五金"),
        ("", "", "钣金焊接"),
        ("", "", "钣金喷塑"),
        ("", "", "木工"),
        ("", "", "装配"),
    )

    headers = list(STANDARD_BOM_IMPORT_TEMPLATE_LABELS)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "产品BOM模板"
    worksheet.freeze_panes = "A2"
    option_sheet = workbook.create_sheet("填写说明")
    option_sheet.sheet_view.showGridLines = False
    option_sheet.sheet_view.zoomScale = 90

    header_fill = PatternFill("solid", fgColor="2563EB")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
    for column_index, label in enumerate(headers, start=1):
        cell = worksheet.cell(row=1, column=column_index, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if label == "车间工艺":
            cell.comment = Comment("多个工艺请使用“ → ”连接，完整选项见填写说明页。", "产品档案")

    value_font = Font(name="Microsoft YaHei", size=10, color="334155")
    instruction_fill = PatternFill("solid", fgColor="EFF6FF")
    instruction_header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1E3A8A")
    border_side = Side(style="thin", color="D9E2EC")
    cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)
    for row_index, values in enumerate(instruction_rows, start=1):
        for column_index, value in enumerate(values, start=1):
            cell = option_sheet.cell(row=row_index, column=column_index, value=value)
            cell.font = instruction_header_font if row_index == 1 else value_font
            cell.fill = instruction_fill if row_index == 1 else PatternFill(fill_type=None)
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for row_index, values in enumerate(option_rows, start=1):
        for column_index, value in enumerate(values, start=6):
            cell = option_sheet.cell(row=row_index, column=column_index, value=value)
            cell.font = instruction_header_font if row_index == 1 else value_font
            cell.fill = instruction_fill if row_index == 1 else PatternFill(fill_type=None)
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="center", vertical="center")
    for column, width in {"A": 24, "B": 14, "C": 58, "D": 28, "F": 16, "G": 16, "H": 24}.items():
        option_sheet.column_dimensions[column].width = width
    option_sheet.freeze_panes = "A2"

    workbook.defined_names.add(DefinedName(
        "ProductBomMaterialCategories",
        attr_text="'填写说明'!$F$2:$F$4",
    ))
    workbook.defined_names.add(DefinedName(
        "ProductBomSupplyTypes",
        attr_text="'填写说明'!$G$2:$G$4",
    ))

    category_column = headers.index("物料分类") + 1
    category_validation = DataValidation(type="list", allow_blank=True)
    category_validation.formula1 = "=ProductBomMaterialCategories"
    category_validation.errorTitle = "选项错误"
    category_validation.error = "请从填写说明中的物料分类中选择"
    category_validation.showErrorMessage = True
    worksheet.add_data_validation(category_validation)
    category_validation.add(f"{get_column_letter(category_column)}2:{get_column_letter(category_column)}1001")

    supply_column = headers.index("来源类型") + 1
    supply_validation = DataValidation(type="list", allow_blank=True)
    supply_validation.formula1 = "=ProductBomSupplyTypes"
    supply_validation.errorTitle = "选项错误"
    supply_validation.error = "请从填写说明中的来源类型中选择"
    supply_validation.showErrorMessage = True
    worksheet.add_data_validation(supply_validation)
    supply_validation.add(f"{get_column_letter(supply_column)}2:{get_column_letter(supply_column)}1001")

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@csrf_exempt
def standard_bom_import_template(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    response = HttpResponse(
        standard_bom_import_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        "attachment; filename=standard-bom-import-template.xlsx; "
        f"filename*=UTF-8''{quote('产品BOM导入模板.xlsx')}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def append_standard_bom_import_error(rows, message):
    for row in rows:
        if message not in row["errors"]:
            row["errors"].append(message)


def standard_bom_material_field_present(field, value):
    if field == "workshop_process":
        return bool(value)
    if field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
        return value is not None
    return bool(text(value))


def standard_bom_material_field_text(field, value):
    if field == "workshop_process":
        return base_bom_workshop_process_text(value)
    if field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
        return optional_decimal_to_text(value)
    return text(value)


def build_standard_bom_import_plan(product, rows, *, lock=False):
    rows_by_code = {}
    for row in rows:
        code = row["material_code"]
        if code:
            rows_by_code.setdefault(code, []).append(row)
    material_codes = sorted(rows_by_code)
    materials_query = (
        ProductArchiveBaseBomMaterial.objects
        .annotate(import_material_code=Upper("material_code"))
        .filter(import_material_code__in=material_codes)
    )
    if lock:
        materials_query = materials_query.select_for_update()
    existing_by_code = {item.material_code.upper(): item for item in materials_query.order_by("id")}

    core_fields = (
        ("material_name", "物料名称"),
        ("material_spec", "物料规格"),
        ("material_category", "物料分类"),
        ("supply_type", "来源类型"),
        ("unit", "单位"),
        ("workshop_process", "车间工艺"),
    )
    material_fields = (
        *core_fields,
        *((field, label) for field, label, _max_length, _uppercase in STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS),
        *STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS,
    )
    material_plans = []
    material_plan_by_code = {}
    summary = {
        "currentNodeCount": ProductArchiveStandardBomNode.objects.filter(
            bom__product_id=product.pk,
        ).count(),
        "nodeCount": len(rows),
        "topLevelCount": sum(1 for row in rows if row["depth"] == 1),
        "materialCount": len(material_codes),
        "created": 0,
        "reused": 0,
        "unlinked": 0,
        "errorRows": 0,
        "recognizedFieldCount": len(STANDARD_BOM_IMPORT_RECOGNIZED_LABELS),
    }
    summary["nodeCountDelta"] = summary["nodeCount"] - summary["currentNodeCount"]
    imported_code_counts = Counter(row["material_code"] for row in rows if row["material_code"])
    current_code_counts = Counter(
        text(code).upper()
        for code in ProductArchiveStandardBomNode.objects.filter(
            bom__product_id=product.pk,
        ).values_list("material__material_code", flat=True)
        if text(code)
    )
    summary["unlinked"] = sum(
        max(0, count - imported_code_counts.get(code, 0))
        for code, count in current_code_counts.items()
    )
    for code in material_codes:
        code_rows = rows_by_code[code]
        representative = code_rows[0]
        existing = existing_by_code.get(code)
        desired_fields = {}
        if existing is None:
            action = "create"
            summary["created"] += 1
            for row in code_rows:
                for message in row.get("material_errors") or []:
                    append_standard_bom_import_error([row], message)
            for field, label in material_fields:
                values = {
                    standard_bom_material_field_text(field, row.get(field))
                    for row in code_rows
                    if standard_bom_material_field_present(field, row.get(field))
                }
                if len(values) > 1:
                    append_standard_bom_import_error(code_rows, f"同一物料代码的{label}不一致")
                if field == "workshop_process":
                    empty_value = []
                elif field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
                    empty_value = None
                else:
                    empty_value = ""
                desired_fields[field] = next(
                    (
                        row[field]
                        for row in code_rows
                        if standard_bom_material_field_present(field, row.get(field))
                    ),
                    empty_value,
                )
            if desired_fields.get("net_weight") is not None and desired_fields.get("gross_weight") is None:
                try:
                    desired_fields["gross_weight"] = default_base_bom_gross_weight(
                        desired_fields["net_weight"]
                    )
                except ValueError as exc:
                    append_standard_bom_import_error(code_rows, str(exc))
            desired_fields["material_status"] = representative["material_status"]
            if not desired_fields["material_name"]:
                append_standard_bom_import_error(code_rows, "新增物料时物料名称必填")
        else:
            action = "reuse"
            summary["reused"] += 1
        plan = {
            "code": code,
            "existing": existing,
            "desired_fields": desired_fields,
            "action": action,
            "changes": [],
            "rows": code_rows,
        }
        material_plans.append(plan)
        material_plan_by_code[code] = plan

    for plan in material_plans:
        plan["shared_product_count"] = 0
        plan["shared_node_count"] = 0

    children_by_parent = Counter(row["parent_client_id"] for row in rows if row["parent_client_id"])
    for row in rows:
        material_plan = material_plan_by_code.get(row["material_code"])
        existing = material_plan.get("existing") if material_plan else None
        desired_fields = material_plan.get("desired_fields", {}) if material_plan else {}
        material_category = text(desired_fields.get("material_category")) or (
            text(existing.material_category) if existing is not None else ""
        )
        supply_type = text(desired_fields.get("supply_type")) or (
            text(existing.supply_type) if existing is not None else ""
        )
        if children_by_parent[row["client_id"]] or material_category == "组件":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_COMPONENT
        elif material_category == "原材料":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_MATERIAL
        elif supply_type == "外购":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_PURCHASED
        else:
            row["node_type"] = ProductArchiveStandardBomNode.NODE_PART
    summary["errorRows"] = sum(1 for row in rows if row["errors"])
    return {
        "product": product,
        "rows": rows,
        "material_plans": material_plans,
        "material_plan_by_code": material_plan_by_code,
        "summary": summary,
        "has_errors": summary["errorRows"] > 0,
    }


def standard_bom_import_plan_fingerprint(plan):
    payload = {
        "rows": [
            {
                "rowNumber": row["row_number"],
                "parentClientId": row["parent_client_id"],
                "sourceFields": row["source_fields"],
            }
            for row in plan["rows"]
        ],
        "materials": [
            {
                "code": material_plan["code"],
                "existingId": material_plan["existing"].pk if material_plan["existing"] is not None else None,
                "action": material_plan["action"],
                "desiredFields": material_plan["desired_fields"],
            }
            for material_plan in plan["material_plans"]
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def standard_bom_import_preview_payload(plan, *, will_create_bom=False):
    action_labels = {
        "create": "新增物料",
        "reuse": "引用物料",
    }
    entries = []
    for row in plan["rows"]:
        material_plan = plan["material_plan_by_code"].get(row["material_code"], {})
        action = material_plan.get("action", "reuse")
        existing = material_plan.get("existing")
        desired_fields = material_plan.get("desired_fields", {})

        def effective_value(field):
            imported_value = desired_fields.get(field)
            if standard_bom_material_field_present(field, imported_value):
                return imported_value
            return getattr(existing, field, imported_value) if existing is not None else imported_value

        entries.append({
            "rowNumber": row["row_number"],
            "level": text(row["source_fields"].get("层次")),
            "depth": row["depth"],
            "parentRowNumber": int(row["parent_client_id"].replace("import-row-", "") or 0) if row["parent_client_id"] else None,
            "materialCode": row["material_code"],
            "materialName": standard_bom_material_field_text("material_name", effective_value("material_name")),
            "materialSpec": standard_bom_material_field_text("material_spec", effective_value("material_spec")),
            "quantity": optional_decimal_to_text(row["quantity"]),
            "unit": standard_bom_material_field_text("unit", effective_value("unit")),
            "supplyType": standard_bom_material_field_text("supply_type", effective_value("supply_type")),
            "nodeType": row["node_type"],
            "nodeTypeLabel": STANDARD_BOM_NODE_TYPE_LABELS.get(row["node_type"], row["node_type"]),
            "materialAction": action,
            "materialActionLabel": action_labels[action],
            "changes": list(material_plan.get("changes") or []),
            "sharedProductCount": int(material_plan.get("shared_product_count") or 0),
            "sharedNodeCount": int(material_plan.get("shared_node_count") or 0),
            "errors": list(row["errors"]),
            "sourceFields": dict(row["source_fields"]),
        })
    return {
        "hasErrors": plan["has_errors"],
        "willCreateBom": bool(will_create_bom),
        "fingerprint": standard_bom_import_plan_fingerprint(plan),
        "columns": [label for _key, label in STANDARD_BOM_IMPORT_COLUMNS],
        "summary": dict(plan["summary"]),
        "entries": entries,
    }


def apply_standard_bom_import_plan(request, bom, plan):
    user_id, user_name = base_bom_request_creator(request)
    material_by_code = {}
    changed_material_count = 0
    for material_plan in plan["material_plans"]:
        existing = material_plan["existing"]
        desired_fields = material_plan["desired_fields"]
        if existing is None:
            material = ProductArchiveBaseBomMaterial.objects.create(
                material_code=material_plan["code"],
                created_by=user_id,
                created_by_name=user_name,
                updated_by=user_id,
                updated_by_name=user_name,
                **desired_fields,
            )
            changed_material_count += 1
        else:
            material = existing
        material_by_code[material_plan["code"]] = material

    bom.nodes.all().delete()
    created_by_client_id = {}
    for row in plan["rows"]:
        parent = created_by_client_id.get(row["parent_client_id"])
        node = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            parent=parent,
            material=material_by_code[row["material_code"]],
            node_type=row["node_type"],
            quantity=row["quantity"],
            sort_order=row["sort_order"],
            remark=row["remark"],
            **row["source_model_fields"],
        )
        created_by_client_id[row["client_id"]] = node
    return {
        "changedMaterialCount": changed_material_count,
        "nodeCount": len(created_by_client_id),
    }


@csrf_exempt
def standard_bom_export(request):
    if request.method != "GET":
        return method_not_allowed()
    product_id = text(request.GET.get("productId"))
    if not product_id:
        return bad_request("productId 必填")
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if bom is None:
        return bad_request("当前产品暂无标准BOM", status=404)
    try:
        content, node_count = standard_bom_export_xlsx(product, bom)
    except ValueError as exc:
        return bad_request(str(exc), status=409)
    filename = standard_bom_export_filename(product)
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f"attachment; filename=BOM.xlsx; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-BOM-Node-Count"] = str(node_count)
    return response


@csrf_exempt
def standard_bom_import(request):
    if request.method != "POST":
        return method_not_allowed()
    product_id = text(request.POST.get("productId"))
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    action = text(request.POST.get("action") or "preview")
    if action not in {"preview", "confirm"}:
        return bad_request("导入操作类型无效")
    try:
        rows = standard_bom_import_rows_from_upload(
            (request.FILES.getlist("files") or request.FILES.getlist("file") or [None])[0]
        )
    except (ElementTree.ParseError, ValueError) as exc:
        return bad_request(str(exc))

    current_bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if action == "preview":
        plan = build_standard_bom_import_plan(product, rows)
        return json_response({
            "ok": True,
            "productRevision": item_revision(product),
            "bomRevision": item_revision(current_bom) if current_bom is not None else "",
            "preview": standard_bom_import_preview_payload(
                plan,
                will_create_bom=current_bom is None,
            ),
        })

    product_revision = text(request.POST.get("productRevision"))
    bom_revision = text(request.POST.get("bomRevision"))
    preview_fingerprint = text(request.POST.get("previewFingerprint"))
    if not product_revision:
        return bad_request("缺少产品修订号，请重新解析预览", status=409)
    if not preview_fingerprint:
        return bad_request("缺少导入预览校验，请重新解析预览", status=409)
    try:
        with transaction.atomic():
            product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
            if product is None or product.deleted_at is not None:
                return bad_request("产品不存在或已删除", status=409)
            if product_revision != item_revision(product):
                return bad_request("产品已被其他用户更新，请重新解析预览", status=409)
            bom = (
                ProductArchiveStandardBom.objects.select_for_update()
                .filter(product_id=product.pk)
                .first()
            )
            if bom is not None:
                if not bom_revision:
                    return bad_request("缺少BOM修订号，请重新解析预览", status=409)
                if bom_revision != item_revision(bom):
                    return bad_request("标准BOM已被其他用户更新，请重新解析预览", status=409)
            elif bom_revision:
                return bad_request("标准BOM状态已变化，请重新解析预览", status=409)
            plan = build_standard_bom_import_plan(product, rows, lock=True)
            preview = standard_bom_import_preview_payload(plan, will_create_bom=bom is None)
            if preview_fingerprint != preview["fingerprint"]:
                return bad_request("导入文件或物料资料已变化，请重新解析预览", status=409)
            if plan["has_errors"]:
                return json_response({
                    "ok": False,
                    "error": "导入文件存在错误，请修改后重新解析",
                    "message": "导入文件存在错误，请修改后重新解析",
                    "preview": preview,
                }, status=400)
            user_id, user_name = base_bom_request_creator(request)
            if bom is None:
                bom = ProductArchiveStandardBom.objects.create(
                    product=product,
                    created_by=user_id,
                    created_by_name=user_name,
                    updated_by=user_id,
                    updated_by_name=user_name,
                )
            result = apply_standard_bom_import_plan(request, bom, plan)
            bom.updated_by = user_id
            bom.updated_by_name = user_name
            bom.save()
            product.save(update_fields=["updated_at"])
            target_name = archive_item_history_name("product", product)
            history_item = record_archive_history(
                request,
                "product",
                product.pk,
                "导入标准BOM",
                archive_history_summary(
                    f"导入标准BOM「{target_name}」",
                    [
                        archive_history_detail_line("节点数", result["nodeCount"]),
                        archive_history_detail_line("物料数", plan["summary"]["materialCount"]),
                    ],
                ),
                target_name,
            )
            response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
    except IntegrityError:
        return bad_request("导入数据与现有物料代码或图号冲突，请重新解析预览", status=409)
    return json_response({
        "ok": True,
        "productRevision": item_revision(product),
        "item": response_item,
        "summary": {
            **plan["summary"],
            **result,
        },
        "preview": preview,
        "historyItems": [history_to_dict(history_item, request)],
    })


@csrf_exempt
def standard_bom(request):
    if request.method == "GET":
        product_id = text(request.GET.get("productId"))
        if not product_id:
            return bad_request("productId 必填")
        product, denied = standard_bom_product_for_request(request, product_id)
        if denied is not None:
            return denied
        bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
        return json_response({
            "ok": True,
            "product": standard_bom_product_payload(product, request),
            "productRevision": item_revision(product),
            "item": standard_bom_to_dict(bom, request=request, include_structure=True) if bom is not None else None,
        })
    if request.method not in {"POST", "PATCH", "PUT"}:
        return method_not_allowed()
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = text(payload.get("productId"))
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    product_revision = text(payload.get("productRevision"))
    if not product_revision:
        return bad_request("缺少产品修订号，请刷新后重试", status=409)
    node_rows = None
    children_by_parent = None
    if request.method == "POST" and "nodes" in payload:
        try:
            node_rows, children_by_parent = normalize_standard_bom_node_rows(payload.get("nodes"))
            validate_standard_bom_materials(node_rows)
        except RuntimeError as exc:
            return bad_request(str(exc), status=409)
        except ValueError as exc:
            return bad_request(str(exc))
    user_id, user_name = base_bom_request_creator(request)
    if request.method == "POST":
        try:
            with transaction.atomic():
                product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
                if product is None or product.deleted_at is not None:
                    return bad_request("产品不存在或已删除", status=409)
                if product_revision != item_revision(product):
                    return bad_request("产品已被其他用户更新，请刷新后重试", status=409)
                if ProductArchiveStandardBom.objects.filter(product_id=product.pk).exists():
                    return bad_request("该产品已经存在标准BOM，请直接编辑", status=409)
                bom = ProductArchiveStandardBom.objects.create(
                    product=product,
                    remark=bounded_text(payload.get("remark"), 5000, "备注"),
                    created_by=user_id,
                    created_by_name=user_name,
                    updated_by=user_id,
                    updated_by_name=user_name,
                )
                if node_rows is not None:
                    materials = validate_standard_bom_materials(node_rows, lock=True)
                    replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials)
                product.save(update_fields=["updated_at"])
                target_name = archive_item_history_name("product", product)
                history_item = record_archive_history(
                    request,
                    "product",
                    product.pk,
                    "创建标准BOM",
                    archive_history_summary(f"创建标准BOM「{target_name}」"),
                    target_name,
                )
                response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
        except IntegrityError:
            return bad_request("该产品已经存在标准BOM，请刷新后直接编辑", status=409)
        except RuntimeError as exc:
            return bad_request(str(exc), status=409)
        except ValueError as exc:
            return bad_request(str(exc))
        return json_response({
            "ok": True,
            "productRevision": item_revision(product),
            "item": response_item,
            "historyItems": [history_to_dict(history_item, request)],
        }, status=201)

    bom_revision = text(payload.get("revision"))
    if not bom_revision:
        return bad_request("缺少BOM修订号，请刷新后重试", status=409)
    try:
        node_rows, children_by_parent = normalize_standard_bom_node_rows(payload.get("nodes"))
        allowed_deleted_material_ids = set(
            ProductArchiveStandardBomNode.objects.filter(
                bom__product_id=product.pk,
            ).values_list("material_id", flat=True)
        )
        validate_standard_bom_materials(
            node_rows,
            allowed_deleted_material_ids=allowed_deleted_material_ids,
        )
        remark = bounded_text(payload.get("remark"), 5000, "备注") if "remark" in payload else None
    except RuntimeError as exc:
        return bad_request(str(exc), status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    try:
        with transaction.atomic():
            product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
            if product is None or product.deleted_at is not None:
                return bad_request("产品不存在或已删除", status=409)
            bom = (
                ProductArchiveStandardBom.objects.select_for_update()
                .filter(product_id=product.pk)
                .first()
            )
            if bom is None:
                return bad_request("标准BOM不存在，请先创建", status=404)
            if product_revision != item_revision(product) or bom_revision != item_revision(bom):
                return bad_request("标准BOM已被其他用户更新，请刷新后重试", status=409)
            allowed_deleted_material_ids = set(
                bom.nodes.values_list("material_id", flat=True)
            )
            materials = validate_standard_bom_materials(
                node_rows,
                lock=True,
                allowed_deleted_material_ids=allowed_deleted_material_ids,
            )
            replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials)
            if remark is not None:
                bom.remark = remark
            bom.updated_by = user_id
            bom.updated_by_name = user_name
            bom.save()
            product.save(update_fields=["updated_at"])
            target_name = archive_item_history_name("product", product)
            history_item = record_archive_history(
                request,
                "product",
                product.pk,
                "保存标准BOM",
                archive_history_summary(
                    f"保存标准BOM「{target_name}」",
                    [archive_history_detail_line("节点数", len(node_rows))],
                ),
                target_name,
            )
            response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
    except RuntimeError as exc:
        return bad_request(str(exc), status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "productRevision": item_revision(product),
        "item": response_item,
        "historyItems": [history_to_dict(history_item, request)],
    })


@csrf_exempt
def product_bom_bindings(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    message = "独立绑定接口已停用，请在产品BOM中维护结构和数量"
    return json_response({
        "ok": False,
        "code": "PRODUCT_BOM_IS_SINGLE_SOURCE",
        "error": message,
        "message": message,
    }, status=409)


@csrf_exempt
def product_bom_combinations(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = text(payload.get("productId"))
    product_revision = text(payload.get("productRevision"))
    if not product_id or not product_revision:
        return bad_request("productId 和 productRevision 必填")
    try:
        fields = normalize_product_bom_combination_payload(payload)
    except ValueError as exc:
        return bad_request(str(exc))
    bom_group, denied = resolve_product_bom_group_for_combination(request, fields["bom_group_id"])
    if denied is not None:
        return denied
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
    if product is None:
        return bad_request("关联产品不存在或已删除")
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return denied
    user_id, user_name = base_bom_request_creator(request)
    with transaction.atomic():
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
        if product is None or product.deleted_at is not None:
            return bad_request("关联产品不存在或已删除", status=409)
        if product_revision != item_revision(product):
            return bad_request("产品已被其他用户更新，请刷新后重试", status=409)
        material_ids = [item["material_id"] for item in fields["items"]]
        available_material_ids = set(product_bom_available_quantities(product))
        active_material_ids = set(
            ProductArchiveBaseBomMaterial.objects.filter(
                pk__in=material_ids,
                deleted_at__isnull=True,
            ).values_list("pk", flat=True)
        )
        missing_ids = [
            item_id
            for item_id in material_ids
            if item_id not in available_material_ids or item_id not in active_material_ids
        ]
        if missing_ids:
            return bad_request(f"组合物料必须来自当前产品BOM：{', '.join(str(item_id) for item_id in missing_ids[:5])}")
        next_sort_order = (
            ProductArchiveProductBomCombination.objects.filter(product_id=product.pk, bom_group=bom_group)
            .order_by("-sort_order")
            .values_list("sort_order", flat=True)
            .first()
            or 0
        )
        combination = ProductArchiveProductBomCombination.objects.create(
            product_id=product.pk,
            bom_group=bom_group,
            name=fields["name"],
            remark=fields["remark"],
            sort_order=next_sort_order + 1,
            created_by=user_id,
            created_by_name=user_name,
            updated_by=user_id,
            updated_by_name=user_name,
        )
        ProductArchiveProductBomCombinationItem.objects.bulk_create([
            ProductArchiveProductBomCombinationItem(
                combination=combination,
                material_id=item["material_id"],
                quantity=item["quantity"],
                sort_order=index + 1,
            )
            for index, item in enumerate(fields["items"])
        ])
        product.save(update_fields=["updated_at"])
        target_name = archive_item_history_name("product", product)
        summary = archive_history_summary(
            f"新增BOM组合「{target_name}」",
            [archive_history_detail_line("BOM组合", fields["name"])],
        )
        history_item = record_archive_history(
            request,
            "product",
            product.pk,
            "新增BOM组合",
            summary,
            target_name,
        )
        product_payload = product_detail_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product),
            request=request,
        )
        combination_payload = product_bom_combination_to_dict(combination, request=request)
    return json_response({
        "ok": True,
        "product": product_payload,
        "item": combination_payload,
        "historyItems": [history_to_dict(history_item, request)],
    }, status=201)


@csrf_exempt
def product_bom_combination_detail(request, pk):
    if request.method not in {"PATCH", "PUT", "DELETE"}:
        return method_not_allowed()
    denied = bom_permission(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    combination = ProductArchiveProductBomCombination.objects.select_related("product", "bom_group").filter(pk=pk).first()
    if combination is None:
        return bad_request("BOM组合不存在", status=404)
    denied = require_product_bom_combination_permission(request, combination)
    if denied is not None:
        return denied
    denied = require_product_managed_domain_access(request, item=combination.product)
    if denied is not None:
        return denied
    product_revision = text(payload.get("productRevision"))
    combination_revision = text(payload.get("revision") or payload.get("combinationRevision"))
    if not product_revision or not combination_revision:
        return bad_request("缺少产品或组合修订号，请刷新后重试", status=409)
    fields = None
    if request.method != "DELETE":
        try:
            fields = normalize_product_bom_combination_payload(payload)
        except ValueError as exc:
            return bad_request(str(exc))
        bom_group, denied = resolve_product_bom_group_for_combination(
            request,
            fields["bom_group_id"] or str(combination.bom_group_id or ""),
        )
        if denied is not None:
            return denied
    else:
        bom_group = None
    user_id, user_name = base_bom_request_creator(request)
    with transaction.atomic():
        combination = ProductArchiveProductBomCombination.objects.select_for_update().select_related("product", "bom_group").filter(pk=pk).first()
        if combination is None:
            return bad_request("BOM组合不存在", status=404)
        denied = require_product_bom_combination_permission(request, combination)
        if denied is not None:
            return denied
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=combination.product.pk).first()
        if product is None or product.deleted_at is not None:
            return bad_request("关联产品不存在或已删除", status=409)
        if product_revision != item_revision(product) or combination_revision != item_revision(combination):
            return bad_request("BOM组合已被其他用户更新，请刷新后重试", status=409)
        action = "删除BOM组合"
        detail_name = combination.name
        if request.method == "DELETE":
            combination.delete()
        else:
            material_ids = [item["material_id"] for item in fields["items"]]
            existing_material_ids = set(
                ProductArchiveProductBomCombinationItem.objects.filter(
                    combination=combination,
                ).values_list("material_id", flat=True)
            )
            materials = {
                item.pk: item
                for item in ProductArchiveBaseBomMaterial.objects.select_for_update()
                .filter(pk__in=material_ids)
            }
            available_material_ids = set(product_bom_available_quantities(product))
            missing_ids = [
                item_id
                for item_id in material_ids
                if item_id not in materials
                or (
                    (
                        item_id not in available_material_ids
                        or materials[item_id].deleted_at is not None
                    )
                    and item_id not in existing_material_ids
                )
            ]
            if missing_ids:
                return bad_request(f"组合物料必须来自当前产品BOM：{', '.join(str(item_id) for item_id in missing_ids[:5])}")
            combination.name = fields["name"]
            combination.remark = fields["remark"]
            combination.bom_group = bom_group
            combination.updated_by = user_id
            combination.updated_by_name = user_name
            combination.save()
            ProductArchiveProductBomCombinationItem.objects.filter(combination=combination).delete()
            ProductArchiveProductBomCombinationItem.objects.bulk_create([
                ProductArchiveProductBomCombinationItem(
                    combination=combination,
                    material_id=item["material_id"],
                    quantity=item["quantity"],
                    sort_order=index + 1,
                )
                for index, item in enumerate(fields["items"])
            ])
            action = "编辑BOM组合"
            detail_name = fields["name"]
        product.save(update_fields=["updated_at"])
        target_name = archive_item_history_name("product", product)
        summary = archive_history_summary(
            f"{action}「{target_name}」",
            [archive_history_detail_line("BOM组合", detail_name)],
        )
        history_item = record_archive_history(
            request,
            "product",
            product.pk,
            action,
            summary,
            target_name,
        )
        product_payload = product_detail_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product),
            request=request,
        )
    return json_response({
        "ok": True,
        "product": product_payload,
        "historyItems": [history_to_dict(history_item, request)],
    })


@csrf_exempt
def parameter_detail(request, code):
    item = ProductArchiveParameter.objects.filter(code=code).first()
    if item is None:
        return bad_request("参数不存在", status=404)
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        managed_domains = effective_product_managed_domain_names(request)
        allowed_product_ids = None if managed_domains is None else {
            str(value)
            for value in ProductArchiveProduct.objects.filter(product_domain__in=managed_domains).values_list("pk", flat=True)
        }
        return json_response({"ok": True, "item": parameter_to_dict(item, allowed_product_ids)})
    if request.method == "POST":
        denied = require_related_product_domain_access(request, shared_parameter_related_product_ids(item))
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if payload.get("restore") is not True:
            return method_not_allowed()
        if item.deleted_at is None:
            return bad_request("参数不在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        with transaction.atomic():
            item = ProductArchiveParameter.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is None:
                return bad_request("参数不在回收站中", status=409)
            snapshot = (item.payload or {}).get(SHARED_PARAMETER_DELETE_SNAPSHOT_KEY)
            snapshot = snapshot if isinstance(snapshot, dict) else {}
            snapshot_rows = [row for row in list_value(snapshot.get("copies")) if isinstance(row, dict)]
            snapshot_product_ids = sorted({text(row.get("productId")) for row in snapshot_rows if text(row.get("productId"))})
            snapshot_copy_ids = sorted({text(row.get("id")) for row in snapshot_rows if text(row.get("id"))})
            list(ProductArchiveProduct.objects.select_for_update().filter(
                pk__in=product_id_ints(snapshot_product_ids),
            ).order_by("pk"))
            list(ProductArchiveProductParameter.objects.select_for_update().filter(
                code__in=snapshot_copy_ids,
            ).order_by("code"))
            history_item, restored_parameters, related_products = restore_shared_parameter_with_bindings(request, item)
        return json_response({
            "ok": True,
            "item": parameter_to_dict(item),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, parameters=restored_parameters, products=related_products),
        })
    if request.method in {"PUT", "PATCH"}:
        if item.deleted_at is not None:
            return bad_request("请先通过恢复操作还原参数", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        denied = require_related_product_domain_access(request, shared_parameter_related_product_ids(item))
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        request_payload = dict(payload)
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if request.method == "PATCH":
            payload = merge_patch_payload(parameter_to_dict(item), payload)
        try:
            validate_parameter_required_payload(payload)
        except ValueError as exc:
            return bad_request(str(exc))
        next_code = text(payload.get("id") or code)
        if next_code != code and ProductArchiveParameter.objects.filter(code=next_code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        if ProductArchiveProductParameter.objects.filter(code=next_code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        payload["id"] = next_code
        before_payload = parameter_to_dict(item)
        linked_copies = list(shared_parameter_product_copies(code, active_only=False))
        try:
            with transaction.atomic():
                item = ProductArchiveParameter.objects.select_for_update().filter(pk=item.pk).first()
                if item is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                conflict = revision_conflict_response(payload, item)
                if conflict is not None:
                    return conflict
                if item.deleted_at is not None:
                    return bad_request("请先通过恢复操作还原参数", status=409)
                payload = (
                    merge_patch_payload(parameter_to_dict(item), request_payload)
                    if request.method == "PATCH"
                    else dict(request_payload)
                )
                validate_parameter_required_payload(payload)
                next_code = text(payload.get("id") or code)
                if next_code != code and ProductArchiveParameter.objects.filter(code=next_code).exists():
                    return bad_request("参数编号已存在，请更换", status=409)
                if ProductArchiveProductParameter.objects.filter(code=next_code).exists():
                    return bad_request("参数编号已存在，请更换", status=409)
                payload["id"] = next_code
                before_payload = parameter_to_dict(item)
                candidate_product_ids = sorted({
                    text(product_id)
                    for product_id in ProductArchiveProductParameter.objects.filter(
                        source_parameter_id=code,
                    ).values_list("product_id", flat=True)
                    if text(product_id)
                })
                locked_product_ids = {
                    str(value)
                    for value in ProductArchiveProduct.objects.select_for_update().filter(
                    pk__in=product_id_ints(candidate_product_ids),
                    ).order_by("pk").values_list("pk", flat=True)
                }
                linked_copies = list(ProductArchiveProductParameter.objects.select_for_update().filter(
                    source_parameter_id=code,
                ).order_by("code"))
                actual_product_ids = {
                    text(copy.product_id) for copy in linked_copies if text(copy.product_id)
                }
                if not actual_product_ids.issubset(locked_product_ids):
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                saved = upsert_parameter(payload, create_only=next_code != code)
                if saved.code != code:
                    for copy in linked_copies:
                        copy.source_parameter_id = saved.code
                        copy.payload = {**(copy.payload or {}), "sourceParameterId": saved.code}
                        copy.save(update_fields=["source_parameter_id", "payload", "updated_at"])
                    remap_legacy_shared_parameter_source(code, saved.code)
                    replace_parameter_id_in_product_orders(code, saved.code)
                    remap_history_target("parameter", code, saved.code)
                    ProductArchiveParameter.objects.filter(code=code).exclude(pk=saved.pk).delete()
                updated_parameters, affected_product_ids = sync_shared_parameter_product_copy_content(saved)
                related_products = refresh_product_parameter_previews_for_product_ids(affected_product_ids)
                history_item = record_archive_mutation(
                    request,
                    "parameter",
                    saved,
                    "编辑参数",
                    before=before_payload,
                    after=parameter_to_dict(saved),
                )
                record_parameter_product_history_changes(
                    request,
                    before_payload,
                    parameter_to_dict(saved),
                )
        except IntegrityError:
            return bad_request("参数编号或产品绑定已存在", status=409)
        except ValueError as exc:
            return bad_request(str(exc))
        return json_response({
            "ok": True,
            "item": parameter_to_dict(saved),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, parameters=updated_parameters, products=related_products),
        })
    if request.method == "DELETE":
        if item.deleted_at is not None:
            return bad_request("参数已在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        denied = require_related_product_domain_access(request, shared_parameter_related_product_ids(item))
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        with transaction.atomic():
            item = ProductArchiveParameter.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is not None:
                return bad_request("参数已在回收站中", status=409)
            candidate_product_ids = sorted({
                text(product_id)
                for product_id in ProductArchiveProductParameter.objects.filter(
                    source_parameter_id=code,
                    deleted_at__isnull=True,
                ).values_list("product_id", flat=True)
                if text(product_id)
            })
            locked_product_ids = {
                str(value)
                for value in ProductArchiveProduct.objects.select_for_update().filter(
                    pk__in=product_id_ints(candidate_product_ids),
                ).order_by("pk").values_list("pk", flat=True)
            }
            linked_copy_ids = list(ProductArchiveProductParameter.objects.select_for_update().filter(
                source_parameter_id=code,
                deleted_at__isnull=True,
            ).order_by("code").values_list("code", flat=True))
            if set(candidate_product_ids) - locked_product_ids:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            history_item, linked_parameters, affected_product_ids = soft_delete_shared_parameter_with_bindings(request, item)
            related_products = refresh_product_parameter_previews_for_product_ids(affected_product_ids)
        return json_response({
            "ok": True,
            "item": parameter_to_dict(item),
            "historyItem": history_to_dict(history_item, request),
            "unboundParameterIds": [parameter.code for parameter in linked_parameters],
            "unboundProductIds": affected_product_ids,
            "related": {
                "parameters": [product_parameter_to_dict(parameter) for parameter in linked_parameters],
                "products": product_list_to_dicts(related_products, request=request, ensure_thumbnails=True),
            },
        })
    return method_not_allowed()


@csrf_exempt
def shared_parameter_relation(request, code):
    if request.method != "PATCH":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    if not isinstance(payload.get("addProductIds"), list) or not isinstance(payload.get("removeProductIds"), list):
        return bad_request("关联产品变更必须是数组")
    if not isinstance(payload.get("productRevisions"), dict):
        return bad_request("缺少关联产品修订号，请刷新后重试", status=409)
    added_ids = product_id_texts(payload["addProductIds"])
    removed_ids = product_id_texts(payload["removeProductIds"])
    changed_ids = product_id_texts([*added_ids, *removed_ids])
    if (
        not changed_ids
        or len(changed_ids) != len(added_ids) + len(removed_ids)
        or len(added_ids) != len(payload["addProductIds"])
        or len(removed_ids) != len(payload["removeProductIds"])
    ):
        return bad_request("请选择不重复的关联产品")
    if len(changed_ids) > 100:
        return bad_request("每次最多变更100个关联产品")
    try:
        with transaction.atomic():
            source = ProductArchiveParameter.objects.select_for_update().filter(code=code).first()
            if source is None:
                return bad_request("参数不存在", status=404)
            if source.deleted_at is not None:
                return bad_request("请先通过恢复操作还原参数", status=409)
            conflict = revision_conflict_response(payload, source)
            if conflict is not None:
                return conflict
            denied = require_related_product_domain_access(request, shared_parameter_related_product_ids(source))
            if denied is not None:
                return denied
            products = lock_active_products(changed_ids)
            for product_id in changed_ids:
                product = products[product_id]
                denied = require_product_managed_domain_access(request, item=product)
                if denied is not None:
                    return denied
                if text(payload["productRevisions"].get(product_id)) != item_revision(product):
                    return bad_request("关联产品已被其他用户更新，请刷新后重试", status=409)
            copies = {
                text(copy.product_id): copy
                for copy in ProductArchiveProductParameter.objects.select_for_update().filter(
                    source_parameter_id=code, product_id__in=product_id_ints(changed_ids),
                ).order_by("code")
            }
            before = parameter_to_dict(source)
            current_ids = set(product_id_texts(before["productIds"]))
            if any(product_id in current_ids for product_id in added_ids) or any(product_id not in current_ids for product_id in removed_ids):
                return bad_request("关联关系已变化，请刷新后重试", status=409)
            saved_copies = []
            removed_codes = []
            for product_id in removed_ids:
                copy = copies.get(product_id)
                if copy is not None and copy.deleted_at is None:
                    copy.deleted_at = timezone.now()
                    copy.save(update_fields=["deleted_at", "updated_at"])
                    removed_codes.append(copy.code)
            remove_parameter_ids_from_product_orders(removed_codes)
            for product_id in added_ids:
                copy = copies.get(product_id)
                copy_code = copy.code if copy is not None else product_parameter_copy_code(code, product_id)
                copy_payload = {
                    **parameter_to_dict(source),
                    "id": copy_code,
                    "sourceParameterId": code,
                    "productId": product_id,
                    "productIds": [product_id],
                    "parameterStorage": "product",
                    "scope": "shared",
                    "parameterScope": "shared",
                }
                saved = upsert_product_parameter(copy_payload, create_only=copy is None)
                saved_copies.append(saved)
                product = products[product_id]
                product_payload = dict(product.payload or {})
                order = unique_text_list(product_payload.get("parameterOrder"))
                if saved.code not in order:
                    product_payload["parameterOrder"] = [*order, saved.code]
                    product.payload = product_payload
                    product.save(update_fields=["payload", "updated_at"])
            # Older records can still carry product IDs on the source row.
            legacy_ids = product_id_texts(source.product_ids or (source.payload or {}).get("productIds"))
            if any(product_id in legacy_ids for product_id in removed_ids):
                source.product_ids = product_id_ints([product_id for product_id in legacy_ids if product_id not in removed_ids])
                source.payload = {**(source.payload or {}), "productIds": source.product_ids}
                source.save(update_fields=["product_ids", "payload", "updated_at"])
            else:
                source.save(update_fields=["updated_at"])
            after = parameter_to_dict(source)
            related_products = refresh_product_parameter_previews_for_product_ids(changed_ids)
            history_item = record_archive_mutation(request, "parameter", source, "调整关联产品", before=before, after=after)
            record_parameter_product_history_changes(request, before, after)
    except IntegrityError:
        return bad_request("参数编号或产品绑定已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc), status=409)
    return json_response({
        "ok": True,
        "item": after,
        "historyItem": history_to_dict(history_item, request),
        "removedParameterIds": removed_codes,
        "related": product_related_payload(request, parameters=saved_copies, products=related_products),
    })


@csrf_exempt
def shared_parameter_bindings(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    parameter_payload = payload.get("parameter")
    if not isinstance(parameter_payload, dict):
        return bad_request("parameter 必须是对象")
    try:
        validate_parameter_required_payload(parameter_payload)
    except ValueError as exc:
        return bad_request(str(exc))
    if not isinstance(payload.get("productIds"), list):
        return bad_request("productIds 必须是数组")
    requested_product_orders = payload.get("productOrders")
    if requested_product_orders is not None and not isinstance(requested_product_orders, dict):
        return bad_request("productOrders 必须是对象")
    requested_product_revisions = payload.get("productRevisions")
    if not isinstance(requested_product_revisions, dict):
        return bad_request("缺少关联产品修订号，请刷新后重试", status=409)
    requested_copy_ids = payload.get("copyIds")
    if requested_copy_ids is not None and not isinstance(requested_copy_ids, dict):
        return bad_request("copyIds 必须是对象")
    target_product_ids = unique_text_list(payload["productIds"])
    try:
        validate_active_product_ids(target_product_ids)
    except ValueError as exc:
        return bad_request(str(exc))
    for product in ProductArchiveProduct.objects.filter(pk__in=product_id_ints(target_product_ids)):
        denied = require_product_managed_domain_access(request, item=product)
        if denied is not None:
            return denied

    original_code = text(payload.get("originalId"))
    next_code = text(parameter_payload.get("id") or original_code)
    if not next_code:
        return bad_request("参数编号必填")
    existing_master = None
    if original_code:
        existing_master = ProductArchiveParameter.objects.filter(code=original_code).first()
        if existing_master is None:
            return bad_request("参数不存在", status=404)
        if existing_master.deleted_at is not None:
            return bad_request("请先通过恢复操作还原参数", status=409)
        denied = require_related_product_domain_access(request, shared_parameter_related_product_ids(existing_master))
        if denied is not None:
            return denied
        conflict = revision_conflict_response(parameter_payload, existing_master)
        if conflict is not None:
            return conflict
    elif ProductArchiveParameter.objects.filter(code=next_code).exists() or ProductArchiveProductParameter.objects.filter(code=next_code).exists():
        return bad_request("参数编号已存在，请更换", status=409)
    if next_code != original_code and ProductArchiveParameter.objects.filter(code=next_code).exists():
        return bad_request("参数编号已存在，请更换", status=409)
    if ProductArchiveProductParameter.objects.filter(code=next_code).exists():
        return bad_request("参数编号已存在，请更换", status=409)

    before_payload = parameter_to_dict(existing_master) if existing_master is not None else {}
    try:
        with transaction.atomic():
            if existing_master is not None:
                existing_master = ProductArchiveParameter.objects.select_for_update().filter(pk=existing_master.pk).first()
                if existing_master is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                conflict = revision_conflict_response(parameter_payload, existing_master)
                if conflict is not None:
                    return conflict
                if existing_master.deleted_at is not None:
                    return bad_request("请先通过恢复操作还原参数", status=409)
                before_payload = parameter_to_dict(existing_master)
            candidate_source_codes = [code for code in {original_code, next_code} if code]
            existing_product_ids = [
                text(product_id)
                for product_id in ProductArchiveProductParameter.objects.filter(
                    source_parameter_id__in=candidate_source_codes,
                    deleted_at__isnull=True,
                ).values_list("product_id", flat=True)
                if text(product_id)
            ]
            product_ids_to_lock = unique_text_list([*target_product_ids, *existing_product_ids])
            locked_products = {
                str(product.pk): product
                for product in ProductArchiveProduct.objects.select_for_update().filter(
                    pk__in=product_id_ints(product_ids_to_lock),
                ).order_by("pk")
            }
            if any(
                not text(requested_product_revisions.get(product_id))
                for product_id in product_ids_to_lock
            ):
                return bad_request("缺少关联产品修订号，请刷新后重试", status=409)
            for product_id, product in locked_products.items():
                if text(requested_product_revisions.get(product_id)) != item_revision(product):
                    return bad_request("关联产品已被其他用户更新，请刷新后重试", status=409)
            for product_id in target_product_ids:
                product = locked_products.get(product_id)
                if product is None or product.deleted_at is not None:
                    raise ValueError("关联产品不存在或已删除")
            saved = upsert_parameter({**parameter_payload, "id": next_code}, create_only=next_code != original_code)
            source_codes = [code for code in {original_code, saved.code} if code]
            existing_copies = list(ProductArchiveProductParameter.objects.select_for_update().filter(
                source_parameter_id__in=source_codes,
            ))
            if original_code and saved.code != original_code:
                for copy in existing_copies:
                    copy.source_parameter_id = saved.code
                    copy.payload = {**(copy.payload or {}), "sourceParameterId": saved.code}
                    copy.save(update_fields=["source_parameter_id", "payload", "updated_at"])
                remap_legacy_shared_parameter_source(original_code, saved.code)
                replace_parameter_id_in_product_orders(original_code, saved.code)
                remap_history_target("parameter", original_code, saved.code)
                ProductArchiveParameter.objects.filter(code=original_code).exclude(pk=saved.pk).delete()

            copies_by_product = {
                text(copy.product_id): copy
                for copy in existing_copies
                if text(copy.product_id)
            }
            removed_copies = [
                copy for product_id, copy in copies_by_product.items()
                if product_id not in target_product_ids and copy.deleted_at is None
            ]
            now = timezone.now()
            for copy in removed_copies:
                copy.deleted_at = now
                copy.save(update_fields=["deleted_at", "updated_at"])
            remove_parameter_ids_from_product_orders([copy.code for copy in removed_copies])

            saved_copies = []
            for product_id in target_product_ids:
                copy = copies_by_product.get(product_id)
                requested_copy_id = text(
                    requested_copy_ids.get(product_id)
                    if isinstance(requested_copy_ids, dict)
                    else ""
                )
                next_copy_id = copy.code if copy is not None else requested_copy_id or product_parameter_copy_code(saved.code, product_id)
                if copy is None and (
                    ProductArchiveParameter.objects.filter(code=next_copy_id).exists()
                    or ProductArchiveProductParameter.objects.filter(code=next_copy_id).exists()
                ):
                    raise ValueError("产品参数编号已存在，请刷新后重试")
                copy_payload = {
                    **parameter_payload,
                    "id": next_copy_id,
                    "sourceParameterId": saved.code,
                    "productId": product_id,
                    "productIds": [product_id],
                    "parameterStorage": "product",
                    "scope": "shared",
                    "parameterScope": "shared",
                }
                saved_copy = upsert_product_parameter(copy_payload, create_only=copy is None)
                saved_copies.append(saved_copy)
                product = locked_products[product_id]
                product_payload = dict(product.payload or {})
                requested_order = (
                    requested_product_orders.get(product_id)
                    if isinstance(requested_product_orders, dict)
                    else None
                )
                current_order = unique_text_list(product_payload.get("parameterOrder"))
                parameter_order = unique_text_list(
                    requested_order if isinstance(requested_order, list) else current_order
                )
                valid_parameter_ids = set(ProductArchiveProductParameter.objects.filter(
                    product_id=product_id,
                    deleted_at__isnull=True,
                ).values_list("code", flat=True))
                parameter_order = [code for code in parameter_order if code in valid_parameter_ids]
                for current_code in current_order:
                    if current_code in valid_parameter_ids and current_code not in parameter_order:
                        parameter_order.append(current_code)
                if saved_copy.code not in parameter_order:
                    parameter_order.append(saved_copy.code)
                if parameter_order != current_order:
                    product_payload["parameterOrder"] = parameter_order
                    product.payload = product_payload
                    product.save(update_fields=["payload", "updated_at"])

            related_products = refresh_product_parameter_previews_for_product_ids([
                *target_product_ids,
                *[text(copy.product_id) for copy in removed_copies],
            ])
            history_item = record_archive_mutation(
                request,
                "parameter",
                saved,
                "编辑参数" if existing_master is not None else "新增参数",
                before=before_payload,
                after=parameter_to_dict(saved),
            )
            record_parameter_product_history_changes(
                request,
                before_payload,
                parameter_to_dict(saved),
                added_action="绑定参数" if existing_master is not None else "新增参数",
            )
    except IntegrityError:
        return bad_request("参数编号或产品绑定已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))

    return json_response({
        "ok": True,
        "item": parameter_to_dict(saved),
        "historyItem": history_to_dict(history_item, request),
        "removedParameterIds": [copy.code for copy in removed_copies],
        "related": product_related_payload(
            request,
            parameters=saved_copies,
            products=related_products,
        ),
    }, status=200 if existing_master is not None else 201)


@csrf_exempt
def product_parameters(request):
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        queryset = archive_queryset(ProductArchiveProductParameter, request)
        managed_domains = effective_product_managed_domain_names(request)
        if managed_domains is not None:
            queryset = queryset.filter(product__product_domain__in=managed_domains)
        product_id = text(request.GET.get("productId") or request.GET.get("product_id"))
        if product_id:
            queryset = queryset.filter(product_id=product_id)
        keyword = text(request.GET.get("q"))
        if keyword:
            queryset = queryset.filter(
                Q(code__icontains=keyword)
                | Q(source_parameter_id__icontains=keyword)
                | Q(bid__icontains=keyword)
                | Q(tender__icontains=keyword)
                | Q(scheme__icontains=keyword)
                | Q(tag__icontains=keyword)
                | Q(note__icontains=keyword)
            )
        if pagination_requested(request):
            try:
                result = paginated_queryset_payload(request, queryset, lambda rows: [product_parameter_to_dict(item) for item in rows], default_page_size=250)
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        return json_response({"ok": True, "items": [product_parameter_to_dict(item) for item in queryset]})
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = text(payload.get("productId") or (unique_text_list(payload.get("productIds")) or [""])[0])
    denied = require_related_product_domain_access(request, [product_id])
    if denied is not None:
        return denied
    try:
        code = text(payload.get("id"))
        if not code:
            return bad_request("参数编号必填")
        if ProductArchiveParameter.objects.filter(code=code).exists() or ProductArchiveProductParameter.objects.filter(code=code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        validate_parameter_required_payload(payload)
        source_code = text(payload.get("sourceParameterId"))
        if source_code and product_id and ProductArchiveProductParameter.objects.filter(
            source_parameter_id=source_code,
            product_id=product_id,
        ).exists():
            return bad_request("该产品已绑定此共有参数", status=409)
        with transaction.atomic():
            if source_code:
                source_parameter = ProductArchiveParameter.objects.select_for_update().filter(code=source_code).first()
                if source_parameter is None or source_parameter.deleted_at is not None:
                    return bad_request("来源共有参数不存在或已删除")
            lock_active_products([product_id])
            item = upsert_product_parameter(payload, create_only=True)
            related_products = refresh_product_parameter_previews_for_product_ids(parameter_product_id_list(item))
            history_item = record_archive_mutation(
                request,
                "parameter",
                item,
                "新增产品参数",
                after=product_parameter_to_dict(item),
            )
            record_parameter_product_history_changes(
                request,
                {},
                product_parameter_to_dict(item),
                added_action="新增参数",
            )
    except IntegrityError:
        return bad_request("参数编号或产品绑定已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "item": product_parameter_to_dict(item),
        "historyItem": history_to_dict(history_item, request),
        "related": product_related_payload(request, products=related_products),
    }, status=201)


@csrf_exempt
def product_parameter_bindings(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = product_id_text(payload.get("productId"))
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
    if product is None:
        return bad_request("关联产品不存在或已删除")
    if not text(payload.get("productRevision")):
        return bad_request("缺少产品修订号，请刷新后重试", status=409)
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return denied
    parameter_payloads = payload.get("parameters")
    if not isinstance(parameter_payloads, list) or not parameter_payloads:
        return bad_request("parameters 必须是非空数组")
    if len(parameter_payloads) > 100:
        return bad_request("每次最多绑定100个参数")
    normalized_payloads = []
    codes = []
    for raw_parameter in parameter_payloads:
        if not isinstance(raw_parameter, dict):
            return bad_request("参数数据格式错误")
        parameter_payload = {**raw_parameter, "productId": product_id, "productIds": [product_id]}
        try:
            validate_parameter_required_payload(parameter_payload)
        except ValueError as exc:
            return bad_request(str(exc))
        code = text(parameter_payload.get("id"))
        if not code:
            return bad_request("参数编号必填")
        codes.append(code)
        normalized_payloads.append(parameter_payload)
    if len(codes) != len(set(codes)):
        return bad_request("批量参数编号重复", status=409)
    requested_order = payload.get("parameterOrder")
    if requested_order is not None and not isinstance(requested_order, list):
        return bad_request("parameterOrder 必须是数组")
    try:
        with transaction.atomic():
            source_codes = [
                text(parameter_payload.get("sourceParameterId"))
                for parameter_payload in normalized_payloads
                if text(parameter_payload.get("sourceParameterId"))
            ]
            if len(source_codes) != len(set(source_codes)):
                return bad_request("不能重复绑定同一个共有参数", status=409)
            locked_sources = []
            if source_codes:
                locked_sources = list(ProductArchiveParameter.objects.select_for_update().filter(
                    code__in=source_codes,
                ).order_by("code"))
                if len(locked_sources) != len(source_codes) or any(source.deleted_at is not None for source in locked_sources):
                    return bad_request("来源共有参数不存在或已删除")
            product = lock_active_products([product_id])[product_id]
            conflict = revision_conflict_response({"revision": payload.get("productRevision")}, product)
            if conflict is not None:
                return conflict
            sources_by_code = {source.code: source for source in locked_sources}
            copies_by_source = {
                copy.source_parameter_id: copy
                for copy in ProductArchiveProductParameter.objects.select_for_update().filter(
                    product=product, source_parameter_id__in=source_codes,
                )
            }
            occupied_codes = {
                copy.code: copy
                for copy in ProductArchiveProductParameter.objects.filter(code__in=codes)
            }
            if ProductArchiveParameter.objects.filter(code__in=codes).exists():
                return bad_request("参数编号已存在，请刷新后重试", status=409)
            resolved_payloads = []
            code_map = {}
            # Unbinding keeps the unique source/product row. Reuse only that row,
            # and validate the entire batch before restoring or creating anything.
            for parameter_payload in normalized_payloads:
                requested_code = text(parameter_payload.get("id"))
                source_code = text(parameter_payload.get("sourceParameterId"))
                previous_copy = copies_by_source.get(source_code)
                occupied_copy = occupied_codes.get(requested_code)
                if occupied_copy is not None and (previous_copy is None or occupied_copy.pk != previous_copy.pk):
                    return bad_request("参数编号已存在，请刷新后重试", status=409)
                if previous_copy is not None and previous_copy.deleted_at is None:
                    return bad_request("该共有参数已加入当前产品，请刷新后重试", status=409)
                resolved_code = previous_copy.code if previous_copy is not None else requested_code
                code_map[requested_code] = resolved_code
                resolved_payloads.append({
                    **(parameter_to_dict(sources_by_code[source_code]) if source_code else parameter_payload),
                    "id": resolved_code,
                    "sourceParameterId": source_code,
                    "productId": product_id,
                    "productIds": [product_id],
                })
            if len(set(code_map.values())) != len(normalized_payloads):
                return bad_request("批量参数编号重复", status=409)
            saved_parameters = []
            history_items = []
            for parameter_payload in resolved_payloads:
                saved = upsert_product_parameter(
                    parameter_payload,
                    create_only=parameter_payload["sourceParameterId"] not in copies_by_source,
                )
                saved_parameters.append(saved)
                history_items.append(record_archive_mutation(
                    request,
                    "parameter",
                    saved,
                    "绑定参数",
                    after=product_parameter_to_dict(saved),
                ))
                record_parameter_product_history_changes(
                    request,
                    {},
                    product_parameter_to_dict(saved),
                )
            valid_ids = set(ProductArchiveProductParameter.objects.filter(
                product_id=product_id,
                deleted_at__isnull=True,
            ).values_list("code", flat=True))
            current_order = unique_text_list((product.payload or {}).get("parameterOrder"))
            if requested_order is None:
                next_order = list(current_order)
                for saved in saved_parameters:
                    if saved.code not in next_order:
                        next_order.append(saved.code)
            else:
                resolved_order = [code_map.get(code, code) for code in unique_text_list(requested_order)]
                next_order = [code for code in unique_text_list(resolved_order) if code in valid_ids]
                for current_code in current_order:
                    if current_code in valid_ids and current_code not in next_order:
                        next_order.append(current_code)
                for saved in saved_parameters:
                    if saved.code not in next_order:
                        next_order.append(saved.code)
            product_payload = dict(product.payload or {})
            product_payload["parameterOrder"] = next_order
            product.payload = product_payload
            product.save(update_fields=["payload", "updated_at"])
            refresh_product_parameter_preview(product)
    except IntegrityError:
        return bad_request("参数编号或产品绑定已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "items": [product_parameter_to_dict(item) for item in saved_parameters],
        "product": product_to_dict(product, product_field_permissions_for_item(request, product)),
        "historyItems": [history_to_dict(item, request) for item in history_items],
    }, status=201)


@csrf_exempt
def promote_product_parameter(request, code):
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    if not text(payload.get("revision")):
        return bad_request("缺少参数修订号，请刷新后重试", status=409)
    current = ProductArchiveProductParameter.objects.filter(code=code).first()
    if current is None:
        return bad_request("参数不存在", status=404)
    denied = require_related_product_domain_access(request, parameter_product_id_list(current))
    if denied is not None:
        return denied
    try:
        with transaction.atomic():
            product_ids = parameter_product_id_list(current)
            products = lock_active_products(product_ids)
            for product in products.values():
                denied = require_product_managed_domain_access(request, item=product)
                if denied is not None:
                    return denied
            item = ProductArchiveProductParameter.objects.select_for_update().filter(pk=current.pk).first()
            if item is None:
                return bad_request("参数不存在", status=404)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is not None:
                return bad_request("请先通过恢复操作还原参数", status=409)
            before = product_parameter_to_dict(item)
            if item.source_parameter_id or parameter_payload_scope(before) != "unique":
                return bad_request("该参数已是共有参数，不能重复升级", status=409)
            if len(product_ids) != 1 or product_ids[0] not in products:
                return bad_request("独有参数必须关联一个有效产品", status=409)
            source_code = timestamp_code("PARA-SHARED")
            source_payload = normalize_shared_parameter_payload({
                **before,
                "id": source_code,
                "productIds": [],
                "scope": "shared",
                "parameterScope": "shared",
                "parameterStorage": "shared",
            })
            source_payload.pop("revision", None)
            source = ProductArchiveParameter.objects.create(
                code=source_code,
                bid=item.bid,
                tender=item.tender,
                scheme=item.scheme,
                tag=item.tag,
                note=item.note,
                product_ids=[],
                payload=source_payload,
            )
            saved = upsert_product_parameter({
                **before,
                "sourceParameterId": source_code,
                "scope": "shared",
                "parameterScope": "shared",
            })
            after = product_parameter_to_dict(saved)
            history_item = record_archive_mutation(
                request, "parameter", saved, "升级为共有参数", before=before, after=after,
            )
            record_related_product_histories(
                request, product_ids, "升级为共有参数", saved.code,
                [archive_history_detail_line("参数属性", "独有参数 → 共有参数")],
            )
            related_products = refresh_product_parameter_previews_for_product_ids(product_ids)
    except IntegrityError:
        return bad_request("参数编号已存在，请重试", status=409)
    except ValueError as exc:
        return bad_request(str(exc), status=409)
    return json_response({
        "ok": True,
        "item": after,
        "sharedParameter": parameter_to_dict(source),
        "historyItem": history_to_dict(history_item, request),
        "related": product_related_payload(request, products=related_products),
    })


@csrf_exempt
def product_parameter_detail(request, code):
    item = ProductArchiveProductParameter.objects.filter(code=code).first()
    if item is None:
        return bad_request("参数不存在", status=404)
    denied = require_related_product_domain_access(request, parameter_product_id_list(item))
    if denied is not None:
        return denied
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        return json_response({"ok": True, "item": product_parameter_to_dict(item)})
    if request.method == "POST":
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if payload.get("restore") is not True:
            return method_not_allowed()
        if item.deleted_at is None:
            return bad_request("参数不在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        source_code = product_parameter_source_code(item)
        if source_code and not ProductArchiveParameter.objects.filter(code=source_code, deleted_at__isnull=True).exists():
            return bad_request("请先恢复来源共有参数", status=409)
        with transaction.atomic():
            if source_code:
                source_parameter = ProductArchiveParameter.objects.select_for_update().filter(code=source_code).first()
                if source_parameter is None or source_parameter.deleted_at is not None:
                    return bad_request("请先恢复来源共有参数", status=409)
            try:
                locked_products = lock_active_products(parameter_product_id_list(item))
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            item = ProductArchiveProductParameter.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is None:
                return bad_request("参数不在回收站中", status=409)
            if product_parameter_source_code(item) != source_code:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            if not set(parameter_product_id_list(item)).issubset(locked_products):
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            source_code = product_parameter_source_code(item)
            if source_code and not ProductArchiveParameter.objects.filter(code=source_code, deleted_at__isnull=True).exists():
                return bad_request("请先恢复来源共有参数", status=409)
            try:
                item = upsert_product_parameter(product_parameter_to_dict(item))
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            history_item = restore_archive_item(request, item, "parameter", "恢复参数")
            related_products = refresh_product_parameter_previews_for_product_ids(parameter_product_id_list(item))
            record_parameter_product_history_changes(
                request,
                {},
                product_parameter_to_dict(item),
                added_action="恢复参数",
            )
        return json_response({
            "ok": True,
            "item": product_parameter_to_dict(item),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, products=related_products),
        })
    if request.method in {"PUT", "PATCH"}:
        if item.deleted_at is not None:
            return bad_request("请先通过恢复操作还原参数", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        request_payload = dict(payload)
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if request.method == "PATCH":
            payload = merge_patch_payload(product_parameter_to_dict(item), payload)
        try:
            validate_parameter_required_payload(payload)
        except ValueError as exc:
            return bad_request(str(exc))
        target_product_id = text(payload.get("productId") or (unique_text_list(payload.get("productIds")) or [""])[0])
        denied = require_related_product_domain_access(request, [target_product_id])
        if denied is not None:
            return denied
        next_code = text(payload.get("id") or code)
        if next_code != code and ProductArchiveProductParameter.objects.filter(code=next_code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        if ProductArchiveParameter.objects.filter(code=next_code).exists():
            return bad_request("参数编号已存在，请更换", status=409)
        payload["id"] = next_code
        affected_product_ids = parameter_product_id_list(item)
        before_payload = product_parameter_to_dict(item)
        try:
            with transaction.atomic():
                source_codes = sorted({
                    source_code
                    for source_code in (
                        product_parameter_source_code(item),
                        text(request_payload.get("sourceParameterId")),
                    )
                    if source_code
                })
                locked_sources = {
                    source.code: source
                    for source in ProductArchiveParameter.objects.select_for_update().filter(
                        code__in=source_codes,
                    ).order_by("code")
                }
                if any(
                    source_code not in locked_sources or locked_sources[source_code].deleted_at is not None
                    for source_code in source_codes
                ):
                    return bad_request("来源共有参数不存在或已删除")
                locked_product_ids = unique_text_list([*affected_product_ids, target_product_id])
                try:
                    locked_products = lock_active_products(locked_product_ids)
                except ValueError as exc:
                    return bad_request(str(exc), status=409)
                item = ProductArchiveProductParameter.objects.select_for_update().filter(pk=item.pk).first()
                if item is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                conflict = revision_conflict_response(payload, item)
                if conflict is not None:
                    return conflict
                if item.deleted_at is not None:
                    return bad_request("请先通过恢复操作还原参数", status=409)
                payload = (
                    merge_patch_payload(product_parameter_to_dict(item), request_payload)
                    if request.method == "PATCH"
                    else dict(request_payload)
                )
                validate_parameter_required_payload(payload)
                target_product_id = text(payload.get("productId") or (unique_text_list(payload.get("productIds")) or [""])[0])
                if target_product_id not in locked_products:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                denied = require_related_product_domain_access(request, [target_product_id])
                if denied is not None:
                    return denied
                next_code = text(payload.get("id") or code)
                if next_code != code and ProductArchiveProductParameter.objects.filter(code=next_code).exists():
                    return bad_request("参数编号已存在，请更换", status=409)
                if ProductArchiveParameter.objects.filter(code=next_code).exists():
                    return bad_request("参数编号已存在，请更换", status=409)
                payload["id"] = next_code
                target_source_code = text(payload.get("sourceParameterId"))
                if target_source_code and target_source_code not in locked_sources:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                affected_product_ids = parameter_product_id_list(item)
                before_payload = product_parameter_to_dict(item)
                if next_code != code:
                    ProductArchiveProductParameter.objects.filter(pk=item.pk).update(code=next_code)
                saved = upsert_product_parameter(payload)
                affected_product_ids = unique_text_list([*affected_product_ids, *parameter_product_id_list(saved)])
                order_updated_products = []
                if saved.code != code:
                    order_updated_products = replace_parameter_id_in_product_orders(code, saved.code)
                    remap_history_target("parameter", code, saved.code)
                    ProductArchiveProductParameter.objects.filter(code=code).exclude(pk=saved.pk).delete()
                related_products = refresh_product_parameter_previews_for_product_ids([
                    *affected_product_ids,
                    *[str(product.pk) for product in order_updated_products],
                ])
                history_item = record_archive_mutation(
                    request,
                    "parameter",
                    saved,
                    "编辑产品参数",
                    before=before_payload,
                    after=product_parameter_to_dict(saved),
                )
                record_parameter_product_history_changes(
                    request,
                    before_payload,
                    product_parameter_to_dict(saved),
                )
        except IntegrityError:
            return bad_request("参数编号或产品绑定已存在", status=409)
        except ValueError as exc:
            return bad_request(str(exc))
        return json_response({
            "ok": True,
            "item": product_parameter_to_dict(saved),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, products=related_products),
        })
    if request.method == "DELETE":
        if item.deleted_at is not None:
            return bad_request("参数已在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "parameterInfo", "参数")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        affected_product_ids = parameter_product_id_list(item)
        with transaction.atomic():
            source_code = product_parameter_source_code(item)
            if source_code:
                source_parameter = ProductArchiveParameter.objects.select_for_update().filter(code=source_code).first()
                if source_parameter is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            try:
                locked_products = lock_active_products(affected_product_ids)
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            item = ProductArchiveProductParameter.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is not None:
                return bad_request("参数已在回收站中", status=409)
            if product_parameter_source_code(item) != source_code:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            affected_product_ids = parameter_product_id_list(item)
            if not set(affected_product_ids).issubset(locked_products):
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            before_payload = product_parameter_to_dict(item)
            removed_action = "取消绑定参数" if product_parameter_source_code(item) else "删除参数"
            history_item = soft_delete_archive_item(request, item, "parameter", "删除参数")
            updated_products = remove_parameter_ids_from_product_orders([item.code])
            related_products = refresh_product_parameter_previews_for_product_ids([
                *affected_product_ids,
                *[str(product.pk) for product in updated_products],
            ])
            record_parameter_product_history_changes(
                request,
                before_payload,
                {},
                removed_action=removed_action,
            )
        return json_response({
            "ok": True,
            "item": product_parameter_to_dict(item),
            "historyItem": history_to_dict(history_item, request),
            "related": product_related_payload(request, products=related_products),
        })
    return method_not_allowed()


@csrf_exempt
def certificates(request):
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        queryset = filter_certificate_queryset_by_managed_domains(
            archive_queryset(ProductArchiveCertificate, request),
            request,
        )
        keyword = text(request.GET.get("q"))
        if keyword:
            queryset = queryset.filter(
                Q(code__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(material_type__icontains=keyword)
                | Q(product_type__icontains=keyword)
                | Q(preview_text__icontains=keyword)
                | Q(preview_file_name__icontains=keyword)
            )
        if pagination_requested(request):
            try:
                result = paginated_queryset_payload(request, queryset, lambda rows: [certificate_to_dict(item) for item in rows], default_page_size=250)
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        return json_response({"ok": True, "items": [certificate_to_dict(item) for item in queryset]})
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        code = text(payload.get("id"))
        if not code:
            return bad_request("证书编号必填")
        if ProductArchiveCertificate.objects.filter(code=code).exists():
            return bad_request("证书编号已存在，请更换", status=409)
        target_product_ids = normalize_certificate_product_ids(payload)
        denied = require_related_product_domain_access(request, target_product_ids)
        if denied is not None:
            return denied
        validate_certificate_required_payload(payload)
        with transaction.atomic():
            lock_active_products(target_product_ids)
            item = upsert_certificate(payload)
            history_item = record_archive_mutation(
                request,
                "certificate",
                item,
                "新增证书材料",
                after=certificate_to_dict(item),
            )
            record_certificate_product_history_changes(
                request,
                {},
                certificate_to_dict(item),
                added_action="新增证书材料",
            )
    except IntegrityError:
        return bad_request("证书编号已存在，请更换", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "item": certificate_to_dict(item),
        "historyItem": history_to_dict(history_item, request),
    }, status=201)


@csrf_exempt
def certificate_bindings(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = product_id_text(payload.get("productId"))
    certificate_ids = unique_text_list(payload.get("certificateIds"))
    if not product_id or not isinstance(payload.get("certificateIds"), list) or not certificate_ids:
        return bad_request("productId 和 certificateIds 必填")
    if len(certificate_ids) > 100:
        return bad_request("每次最多绑定100个证书")
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
    if product is None:
        return bad_request("关联产品不存在或已删除")
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return denied
    certificates_by_code = {
        item.code: item
        for item in ProductArchiveCertificate.objects.filter(
            code__in=certificate_ids,
            deleted_at__isnull=True,
        )
    }
    missing_ids = [certificate_id for certificate_id in certificate_ids if certificate_id not in certificates_by_code]
    if missing_ids:
        return bad_request(f"证书不存在或已删除：{', '.join(missing_ids[:5])}")
    product_revision = text(payload.get("productRevision"))
    certificate_revisions = payload.get("certificateRevisions")
    if not product_revision or not isinstance(certificate_revisions, dict):
        return bad_request("缺少产品或证书修订号，请刷新后重试", status=409)
    if any(not text(certificate_revisions.get(certificate_id)) for certificate_id in certificate_ids):
        return bad_request("缺少证书修订号，请刷新后重试", status=409)
    bind = payload.get("bind") is not False
    with transaction.atomic():
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
        if product is None or product.deleted_at is not None:
            return bad_request("关联产品不存在或已删除", status=409)
        if product_revision != item_revision(product):
            return bad_request("产品已被其他用户更新，请刷新后重试", status=409)
        locked_certificates = {
            certificate.code: certificate
            for certificate in ProductArchiveCertificate.objects.select_for_update().filter(
                pk__in=[certificates_by_code[certificate_id].pk for certificate_id in certificate_ids],
            ).order_by("code")
        }
        for certificate_id in certificate_ids:
            certificate = locked_certificates.get(certificate_id)
            if certificate is None or certificate.deleted_at is not None:
                return bad_request("证书不存在或已删除", status=409)
            if text(certificate_revisions.get(certificate_id)) != item_revision(certificate):
                return bad_request("证书已被其他用户更新，请刷新后重试", status=409)
            denied = require_related_product_domain_access(request, certificate_product_id_list(certificate))
            if denied is not None:
                return denied
        saved_certificates = []
        history_items = []
        for certificate_id in certificate_ids:
            certificate = locked_certificates[certificate_id]
            before = certificate_to_dict(certificate)
            before_product_ids = certificate_product_id_list(certificate)
            product_ids = list(before_product_ids)
            if bind and product_id not in product_ids:
                product_ids.append(product_id)
            if not bind:
                product_ids = [value for value in product_ids if value != product_id]
            owner_product_id = product_id_text(certificate.owner_product_id)
            if not owner_product_id or (owner_product_id == product_id and not bind):
                owner_product_id = product_ids[0] if product_ids else ""
            saved_certificates.append(certificate)
            if product_ids == before_product_ids and owner_product_id == product_id_text(certificate.owner_product_id):
                continue
            save_certificate_product_ids(certificate, product_ids, owner_product_id)
            history_items.append(record_archive_mutation(
                request,
                "certificate",
                certificate,
                "绑定证书材料" if bind else "解绑证书材料",
                before=before,
                after=certificate_to_dict(certificate),
            ))
            record_certificate_product_history_changes(
                request,
                before,
                certificate_to_dict(certificate),
            )
    return json_response({
        "ok": True,
        "items": [certificate_to_dict(item) for item in saved_certificates],
        "historyItems": [history_to_dict(item, request) for item in history_items],
    })


@csrf_exempt
def certificate_detail(request, code):
    certificate_matches = ProductArchiveCertificate.objects.filter(code=code)
    # The legacy compatibility view can legitimately contain the same
    # certificate number in several product domains (unbound materials are
    # copied into every domain).  Never let a public legacy request choose a
    # physical copy arbitrarily; domain middleware normally routes unique
    # codes before this view is called, while direct callers still get a
    # deterministic conflict response.
    from .domains.context import current_domain
    from .domains.certificate_storage_v1 import installed as certificate_storage_installed
    if current_domain() is None and certificate_storage_installed() and certificate_matches.count() > 1:
        return bad_request("证书编号在多个产品域存在，请从产品域模块打开", status=409)
    item = certificate_matches.first()
    if item is None:
        return bad_request("证书材料不存在", status=404)
    denied = require_related_product_domain_access(request, certificate_product_id_list(item))
    if denied is not None:
        return denied
    if request.method == "GET":
        denied = require_product_archive_module_visible(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        return json_response({"ok": True, "item": certificate_to_dict(item)})
    if request.method == "POST":
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if payload.get("restore") is not True:
            return method_not_allowed()
        if item.deleted_at is None:
            return bad_request("证书材料不在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        with transaction.atomic():
            try:
                locked_products = lock_active_products(certificate_product_id_list(item))
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            item = ProductArchiveCertificate.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is None:
                return bad_request("证书材料不在回收站中", status=409)
            if not set(certificate_product_id_list(item)).issubset(locked_products):
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            try:
                restored_product_ids = validate_active_product_ids(certificate_product_id_list(item))
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            owner_product_id = product_id_text(item.owner_product_id)
            if owner_product_id not in restored_product_ids:
                owner_product_id = restored_product_ids[0] if restored_product_ids else ""
            save_certificate_product_ids(item, restored_product_ids, owner_product_id)
            history_item = restore_archive_item(request, item, "certificate", "恢复证书材料")
            record_certificate_product_history_changes(
                request,
                {},
                certificate_to_dict(item),
                added_action="恢复证书材料",
            )
        return json_response({"ok": True, "item": certificate_to_dict(item), "historyItem": history_to_dict(history_item, request)})
    if request.method in {"PUT", "PATCH"}:
        if item.deleted_at is not None:
            return bad_request("请先通过恢复操作还原证书材料", status=409)
        denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        request_payload = dict(payload)
        conflict = revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        if request.method == "PATCH":
            payload = merge_patch_payload(certificate_to_dict(item), payload)
        try:
            target_product_ids = normalize_certificate_product_ids(payload)
        except ValueError as exc:
            return bad_request(str(exc))
        denied = require_related_product_domain_access(request, target_product_ids)
        if denied is not None:
            return denied
        next_code = text(payload.get("id") or code)
        if next_code != code and ProductArchiveCertificate.objects.filter(code=next_code).exists():
            return bad_request("证书编号已存在，请更换", status=409)
        payload["id"] = next_code
        before_payload = certificate_to_dict(item)
        try:
            validate_certificate_required_payload(payload)
            with transaction.atomic():
                locked_product_ids = unique_text_list([
                    *certificate_product_id_list(item),
                    *target_product_ids,
                ])
                try:
                    locked_products = lock_active_products(locked_product_ids)
                except ValueError as exc:
                    return bad_request(str(exc), status=409)
                item = ProductArchiveCertificate.objects.select_for_update().filter(pk=item.pk).first()
                if item is None:
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                conflict = revision_conflict_response(payload, item)
                if conflict is not None:
                    return conflict
                if item.deleted_at is not None:
                    return bad_request("请先通过恢复操作还原证书材料", status=409)
                payload = (
                    merge_patch_payload(certificate_to_dict(item), request_payload)
                    if request.method == "PATCH"
                    else dict(request_payload)
                )
                try:
                    target_product_ids = normalize_certificate_product_ids(payload)
                except ValueError as exc:
                    return bad_request(str(exc))
                if not set(target_product_ids).issubset(locked_products):
                    return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
                denied = require_related_product_domain_access(request, target_product_ids)
                if denied is not None:
                    return denied
                next_code = text(payload.get("id") or code)
                if next_code != code and ProductArchiveCertificate.objects.filter(code=next_code).exists():
                    return bad_request("证书编号已存在，请更换", status=409)
                payload["id"] = next_code
                try:
                    validate_certificate_required_payload(payload)
                except ValueError as exc:
                    return bad_request(str(exc))
                before_payload = certificate_to_dict(item)
                saved = upsert_certificate(payload)
                if saved.code != code:
                    remap_history_target("certificate", code, saved.code)
                    ProductArchiveCertificate.objects.filter(code=code).exclude(pk=saved.pk).delete()
                history_item = record_archive_mutation(
                    request,
                    "certificate",
                    saved,
                    "编辑证书材料",
                    before=before_payload,
                    after=certificate_to_dict(saved),
                )
                record_certificate_product_history_changes(
                    request,
                    before_payload,
                    certificate_to_dict(saved),
                )
        except IntegrityError:
            return bad_request("证书编号已存在，请更换", status=409)
        except ValueError as exc:
            return bad_request(str(exc))
        cleanup_replaced_archive_files(before_payload, certificate_to_dict(saved))
        return json_response({
            "ok": True,
            "item": certificate_to_dict(saved),
            "historyItem": history_to_dict(history_item, request),
        })
    if request.method == "DELETE":
        if item.deleted_at is not None:
            return bad_request("证书材料已在回收站中", status=409)
        denied = require_product_archive_module_edit(request, "certificateInfo", "证书")
        if denied is not None:
            return denied
        payload = parse_body(request)
        if payload is None:
            return bad_request("请求数据格式错误")
        with transaction.atomic():
            try:
                locked_products = lock_active_products(certificate_product_id_list(item))
            except ValueError as exc:
                return bad_request(str(exc), status=409)
            item = ProductArchiveCertificate.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            conflict = revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            if item.deleted_at is not None:
                return bad_request("证书材料已在回收站中", status=409)
            if not set(certificate_product_id_list(item)).issubset(locked_products):
                return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
            before_payload = certificate_to_dict(item)
            history_item = soft_delete_archive_item(request, item, "certificate", "删除证书材料")
            record_certificate_product_history_changes(
                request,
                before_payload,
                {},
                removed_action="删除证书材料",
            )
        return json_response({"ok": True, "item": certificate_to_dict(item), "historyItem": history_to_dict(history_item, request)})
    return method_not_allowed()


def category_deletion_preview_payload(items, category_key, revision, products=None):
    nodes = category_nodes_by_key(items)
    selected = nodes.get(category_key)
    if selected is None:
        raise ProductCategoryConflictError("分类已变化，请重新加载分类")
    if is_default_category(selected["row"]):
        raise ValueError("默认分类已取消，请刷新后重试")
    path = selected["path"]
    removed_keys = {key for key, entry in nodes.items() if entry["path"][:len(path)] == path}
    node_ids = set(ProductArchiveCategory.objects.filter(key__in=removed_keys).values_list("pk", flat=True))
    rows = products if products is not None else ProductArchiveProduct.objects.only(
        "id", "category_node_id", "product_domain", "level_two", "category", "level_four", "deleted_at",
    ).order_by("pk")
    affected = [item for item in rows if item.category_node_id in node_ids or (
        item.category_node_id is None and product_category_path(item)[:len(path)] == path
    )]
    token_values = [revision, category_key, [(item.pk, item.deleted_at is not None) for item in affected]]
    token = hashlib.sha256(json.dumps(token_values, ensure_ascii=False).encode()).hexdigest()
    return {
        "categoryId": category_key, "revision": revision, "token": token,
        "productCount": len(affected),
        "activeProductCount": sum(item.deleted_at is None for item in affected),
        "recycledProductCount": sum(item.deleted_at is not None for item in affected),
        "removedCategoryCount": len(removed_keys),
        "mediaCategoryCount": sum(category_has_introduction_media(row) for row in ProductArchiveCategory.objects.filter(pk__in=node_ids)),
        "categoryDeleteMode": "blockInUse",
    }


def category_deletion_preview(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    try:
        with transaction.atomic():
            state = lock_configuration_state(PRODUCT_CATEGORY_CONFIGURATION_KEY)
            lock_configuration_state(PRODUCT_PERMISSION_CONFIGURATION_KEY)
            invalidate_request_product_permission_context(request)
            denied = require_product_archive_permission_admin(request)
            if denied is not None:
                return denied
            preview = category_deletion_preview_payload(
                current_category_tree_items(), text(request.GET.get("categoryId")), state.revision,
            )
    except ProductCategoryConflictError as exc:
        return bad_request(str(exc), status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    response = json_response({"ok": True, **preview})
    response["Cache-Control"] = "no-store"
    return response


@csrf_exempt
def categories(request):
    if request.method == "GET":
        revision, items = category_configuration_snapshot()
        return json_response({
            "ok": True,
            "items": items,
            "revision": revision,
            "categoryMaxDepth": 4,
            "categoryDeleteMode": "blockInUse",
        })
    if request.method not in {"PUT", "POST"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("请求内容过大，请缩小后重试")
        return bad_request("请求数据格式错误")
    try:
        next_items = validate_category_tree_items(payload.get("items"))
        if payload.get("categoryDeleteMode") == "moveToDefault":
            raise ProductCategoryConflictError("分类删除规则已更新，请刷新后重试")
        if not next_items and ProductArchiveProduct.objects.exists():
            raise ValueError("存在产品时至少需要保留一个产品域")
        requested_product_updates = payload.get("productUpdates", [])
        if not isinstance(requested_product_updates, list):
            raise ValueError("productUpdates 必须是数组")
        if any(not isinstance(item, dict) for item in requested_product_updates):
            raise ValueError("productUpdates 数组中的每一项都必须是对象")
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_CATEGORY_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            permission_state = lock_configuration_state(PRODUCT_PERMISSION_CONFIGURATION_KEY)
            # Permission membership may have changed while this request waited
            # for the category/permission locks. Recheck the current group state.
            invalidate_request_product_permission_context(request)
            denied = require_product_archive_permission_admin(request)
            if denied is not None:
                return denied
            previous_items = current_category_tree_items()
            validate_category_client_depth(previous_items, next_items, payload.get("categoryMaxDepth"))
            ensure_relational_category_records(previous_items)
            locked_products = list(ProductArchiveProduct.objects.select_for_update().order_by("pk"))
            backfill_product_category_nodes(locked_products)
            category_before = {
                item.pk: product_category_history_payload(item)
                for item in locked_products
            }
            reassigned_products = []
            saved_items = synchronize_category_records(
                next_items,
                locked_products=locked_products, reassigned_products=reassigned_products,
            )
            for product_update in requested_product_updates:
                validate_product_category_path(product_update, saved_items, require_domain=True)
            # Explicit product moves need their own optimistic concurrency
            # check: editing a product does not advance the tree revision.
            locked_by_id = {str(item.pk): item for item in locked_products}
            seen_product_ids = set()
            for product_update in requested_product_updates:
                product_id = product_id_text(product_update.get("id"))
                if not product_id or product_id in seen_product_ids:
                    raise ValueError("调整产品分类时必须提供不重复的产品编号")
                seen_product_ids.add(product_id)
                product = locked_by_id.get(product_id)
                if product is None:
                    raise ProductCategoryConflictError("待调整分类的产品已不存在，请重新加载产品")
                if not text(product_update.get("revision")):
                    raise ProductCategoryConflictError("调整产品分类时缺少产品修订号，请重新加载产品后重试")
                if text(product_update.get("revision")) != item_revision(product):
                    raise ProductCategoryConflictError("产品已被其他用户更新，本次分类调整未保存，请重新加载产品后重试")
            updated_products = synchronize_product_category_caches(locked_products)
            explicitly_updated_products = apply_product_category_updates(requested_product_updates)
            updated_products_by_id = {item.pk: item for item in updated_products}
            updated_products_by_id.update({item.pk: item for item in reassigned_products})
            updated_products_by_id.update({item.pk: item for item in explicitly_updated_products})
            updated_products = list(updated_products_by_id.values())
            history_items = []
            for item in updated_products:
                before = category_before.get(item.pk, {})
                after = product_category_history_payload(item)
                if before == after:
                    continue
                history_items.append(record_archive_mutation(
                    request,
                    "product",
                    item,
                    "调整产品分类",
                    before=before,
                    after=after,
                ))
            domain_renames = category_domain_renames(previous_items, saved_items)
            synchronize_domain_field_permissions(previous_items, saved_items, domain_renames)
            revision = advance_configuration_revision(configuration_state)
            advance_configuration_revision(permission_state)
    except ProductCategoryConflictError as exc:
        return bad_request(str(exc), status=409)
    except IntegrityError:
        return bad_request("分类名称或编号冲突，请刷新后重试", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    invalidate_request_product_permission_context(request)
    return json_response({
        "ok": True,
        "items": saved_items,
        "revision": revision,
        "categoryMaxDepth": 4,
        "categoryDeleteMode": "blockInUse",
        "movedProductCount": len(reassigned_products),
        "products": products_to_dict([item for item in updated_products if item.deleted_at is None], request=request),
        "deletedProducts": products_to_dict([item for item in updated_products if item.deleted_at is not None], request=request),
        "historyItems": [history_to_dict(item, request) for item in history_items],
        "productFieldPermissions": product_field_permission_payload(request),
    })


@csrf_exempt
def history(request):
    if request.method == "GET":
        queryset = history_queryset_for_request(request)
        target_type = text(request.GET.get("targetType") or request.GET.get("module"))
        target_id = text(request.GET.get("targetId"))
        if target_type:
            queryset = queryset.filter(target_type=target_type)
        if target_id:
            queryset = queryset.filter(target_id=target_id)
        if pagination_requested(request):
            try:
                result = paginated_queryset_payload(
                    request,
                    queryset,
                    lambda rows: [history_to_dict(item, request) for item in rows],
                )
            except ValueError as exc:
                return bad_request(str(exc))
            return json_response({"ok": True, **result})
        return json_response({"ok": True, "items": [history_to_dict(item, request) for item in queryset[:300]]})
    return json_response({
        "ok": False,
        "error": "历史记录由业务接口自动生成，不允许单独写入",
        "message": "历史记录由业务接口自动生成，不允许单独写入",
    }, status=405)
