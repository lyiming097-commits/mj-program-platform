import csv
import hashlib
import json
from io import BytesIO
import logging
import mimetypes
import os
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import Case, F, IntegerField, Prefetch, Q, When
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.utils import timezone
from PIL import Image, ImageOps

from .image_quality import (
    PRODUCT_IMAGE_CACHE_VERSION, PRODUCT_IMAGE_DERIVATIVES,
    product_image_cache_lock, product_image_derivatives,
)

from .api_utils import (
    ApiError, api_view, audit, body, clean_text, current_user, decimal_or_none, int_or_none,
    json_value, method, ok, permission_codes, quantity_or_default, require_any_permission, require_permission,
)
from .models import (
    CartItem, Category, MallPriceAccessSetting, MallPricePreference, Product, ProductAttribute, ProductCatalog,
    ProductMedia, ProductPrice, TempProduct,
)
from .pricing import (
    PERCENT_MAX,
    PERCENT_MIN,
    DISPLAY_DURATION_DEFAULT_MINUTES,
    DISPLAY_DURATION_MAX_MINUTES,
    DISPLAY_DURATION_MIN_MINUTES,
    DISPLAY_DURATION_PRICE_TYPES,
    PRICE_TYPE_CONFIG,
    TEMPORARY_PRICE_TYPES,
    price_preference_out,
    price_preference_sort_key,
    display_duration_values,
    user_price_preference,
)
from .price_access_secret import decrypt_price_access_password, encrypt_price_access_password
from .lectern_lengths import validate_lectern_lengths
from .category_utils import clean_category_name
from .product_source import (
    PRODUCT_ASSET_MAX_BYTES,
    ProductSourceError,
    request_product_asset,
    request_product_detail,
    request_product_image,
    request_product_video,
    sync_product_catalog,
)
from .search_utils import filter_queryset_search
from .temp_product_compat import image_urls
from .serializers import (
    PRODUCT_SUMMARY_FIELDS,
    cart_item_out,
    catalog_out,
    category_out,
    category_path,
    commodity_card_out,
    listing_image_url,
    product_out,
    product_summary_out,
)


logger = logging.getLogger(__name__)


PRODUCT_FIELDS = (
    "sku", "name", "brand", "model", "description", "usage_guide", "specs", "unit", "supplier",
    "purchase_cycle", "internal_remark", "tags", "status", "sort_order",
)
LOCAL_PRODUCT_STATUSES = {"draft", "active", "inactive"}
SOURCE_IMAGE_THUMBNAIL_MAX_BYTES = 500 * 1024
MAX_OPTION_PRODUCT_IDS = 100
MAX_ARCHIVE_PRODUCT_ID = 2**63 - 1
PRODUCT_CATEGORY_RELATIONS = (
    "category", "category__parent", "category__parent__parent",
    "category__parent__parent__parent", "mall_catalog",
)


@api_view
def mall_price_preference(request):
    user = current_user(request)
    preference, configured = user_price_preference(user)
    if request.method == "GET":
        return ok(price_preference_out(
            preference,
            configured=configured,
            include_adjustments=False,
        ))
    if request.method != "PUT":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    payload = body(request)
    price_type = str(payload.get("price_type") or "").strip()
    if price_type not in PRICE_TYPE_CONFIG:
        raise ApiError("请选择有效的价格类型", 422, "INVALID_PRICE_TYPE")
    password = payload.get("access_password") or payload.get("password")
    # Opening settings and changing ordinary display tiers need no password.
    # A1 and adjustment writes still require verification on every request.
    protected_write = price_type == MallPricePreference.PRICE_A1 or "adjustments" in payload
    if protected_write or password:
        _require_mall_price_settings_password(password)
    adjustments = payload.get("adjustments")
    if "adjustments" in payload and not isinstance(adjustments, dict):
        raise ApiError("价格调整比例格式无效", 422, "VALIDATION_ERROR")

    values = {}
    for option_type, config in PRICE_TYPE_CONFIG.items():
        if adjustments is None:
            continue
        raw_value = adjustments.get(option_type, 0)
        try:
            value = decimal_or_none(raw_value)
            if value is not None and not value.is_finite():
                raise InvalidOperation
            value = Decimal("0") if value is None else value.quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError):
            raise ApiError(
                f"{config['label']}调整比例须为有效数字",
                422,
                "INVALID_PRICE_ADJUSTMENT",
            )
        if value < PERCENT_MIN or value > PERCENT_MAX:
            raise ApiError(
                f"{config['label']}调整比例须在 {PERCENT_MIN}% 至 {PERCENT_MAX}% 之间",
                422,
                "INVALID_PRICE_ADJUSTMENT",
            )
        values[config["adjustment_field"]] = value

    current_durations = display_duration_values(preference)
    duration_payload = payload.get("display_durations_minutes")
    if not isinstance(duration_payload, dict):
        duration_payload = {}
        if "display_duration_minutes" in payload:
            duration_payload[price_type] = payload.get("display_duration_minutes")
    display_durations = {}
    for duration_type in DISPLAY_DURATION_PRICE_TYPES:
        raw_duration = duration_payload.get(duration_type, current_durations[duration_type])
        try:
            display_duration = int(raw_duration)
        except (TypeError, ValueError) as exc:
            raise ApiError("显示时间须为整数分钟", 422, "INVALID_DISPLAY_DURATION") from exc
        if not DISPLAY_DURATION_MIN_MINUTES <= display_duration <= DISPLAY_DURATION_MAX_MINUTES:
            raise ApiError(
                f"显示时间须在 {DISPLAY_DURATION_MIN_MINUTES} 至 {DISPLAY_DURATION_MAX_MINUTES} 分钟之间",
                422,
                "INVALID_DISPLAY_DURATION",
            )
        display_durations[duration_type] = display_duration
    display_duration_minutes = display_durations.get(price_type, DISPLAY_DURATION_DEFAULT_MINUTES)
    display_expires_at = (
        timezone.now() + timedelta(minutes=display_duration_minutes)
        if price_type in TEMPORARY_PRICE_TYPES
        else None
    )

    preference, _ = MallPricePreference.objects.update_or_create(
        user=user,
        defaults={
            "price_type": price_type,
            "display_duration_minutes": display_duration_minutes,
            "display_durations_minutes": display_durations,
            "display_expires_at": display_expires_at,
            **values,
        },
    )
    return ok(price_preference_out(
        preference, configured=True, include_adjustments=bool(password),
    ), "价格显示设置已保存")


def _mall_price_access_setting():
    setting, _ = MallPriceAccessSetting.objects.get_or_create(key="default")
    return setting


def _price_password_setting_response(setting, message="操作成功"):
    password = decrypt_price_access_password(setting.encrypted_password)
    response = ok({
        "configured": bool(setting.password_hash),
        "password": password,
        "password_available": bool(password),
        "updated_at": setting.updated_at.isoformat(),
    }, message)
    response["Cache-Control"] = "no-store"
    return response


def _require_mall_price_settings_password(password):
    setting = _mall_price_access_setting()
    if not setting.password_hash:
        raise ApiError("价格设置访问密码尚未设置，请联系管理员", 409, "PRICE_PASSWORD_NOT_CONFIGURED")
    if not password or not check_password(str(password), setting.password_hash):
        raise ApiError("访问密码不正确", 403, "INVALID_PRICE_SETTINGS_PASSWORD")


@api_view
def mall_price_access(request):
    user = require_permission(request, "mall.menu")
    setting = _mall_price_access_setting()
    if request.method == "GET":
        return ok({
            "password_configured": bool(setting.password_hash),
            "unlocked": False,
        })
    if request.method != "POST":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    payload = body(request)
    password = str(payload.get("password") or "")
    _require_mall_price_settings_password(password)
    preference, configured = user_price_preference(user)
    return ok({
        "password_configured": True,
        "unlocked": False,
        "preference": price_preference_out(
            preference,
            configured=configured,
            include_adjustments=True,
        ),
    }, "验证成功")


@api_view
def mall_price_password_setting(request):
    require_permission(request, "system.menu")
    setting = _mall_price_access_setting()
    if request.method == "GET":
        return _price_password_setting_response(setting)
    if request.method != "PUT":
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    password = str(body(request).get("password") or "")
    if not password.strip() or len(password) < 6 or len(password) > 64:
        raise ApiError("密码长度须为 6 至 64 个字符", 422, "INVALID_PRICE_SETTINGS_PASSWORD")
    was_configured = bool(setting.password_hash)
    setting.password_hash = make_password(password)
    setting.encrypted_password = encrypt_price_access_password(password)
    setting.save(update_fields=["password_hash", "encrypted_password", "updated_at"])
    audit(
        request,
        object_type="mall_price_access_setting",
        object_id=0,
        action="update",
        before={"configured": was_configured},
        after={"configured": True},
        summary="更新商城价格设置访问密码",
    )
    return _price_password_setting_response(setting, "访问密码已保存")


def _storefront_product_visibility():
    # A product-archive commodity is sellable as a whole once its members are
    # explicitly bound in commodity management. Member lifecycle/status does
    # not hide that commodity from the mall; unbound inactive products remain
    # excluded from storefront listings.
    return Q(status="active") | Q(commodity_info__id__isnull=False)


def _self_made_product_category_filter():
    """Match products at any supported level below the self-made root."""
    return (
        Q(category__name="自制设备", category__parent__isnull=True)
        | Q(
            category__parent__name="自制设备",
            category__parent__parent__isnull=True,
        )
        | Q(
            category__parent__parent__name="自制设备",
            category__parent__parent__parent__isnull=True,
        )
        | Q(category__parent__parent__parent__name="自制设备", category__parent__parent__parent__parent__isnull=True)
    )


def _storefront_category_counts():
    """Count the cards shown by the storefront instead of archive products."""
    identities_by_category = {}
    products = (
        Product.objects
        .filter(is_deleted=False, is_discount=False, is_custom_product=False)
        .filter(_storefront_product_visibility())
        .order_by()
        .values_list(
            "id", "category_id", "category__parent_id", "category__parent__parent_id", "category__parent__parent__parent_id",
            "category__name", "category__parent__name", "category__parent__parent__name", "category__parent__parent__parent__name",
            "commodity_info__id",
        )
    )
    # Only counting identities is necessary here. Avoid loading each product's
    # complete archive snapshot, parameter text and commodity metadata.
    for product_id, category_id, parent_id, grand_id, great_id, name, parent_name, grand_name, great_name, commodity_id in products.iterator():
        domain_name = great_name or grand_name or parent_name or name
        # The self-made storefront intentionally shows commodity cards only.
        if clean_category_name(domain_name) == "自制设备" and not commodity_id:
            continue
        identity = ("commodity", str(commodity_id)) if commodity_id else ("product", product_id)
        for node_id in (category_id, parent_id, grand_id, great_id):
            if node_id is not None:
                identities_by_category.setdefault(node_id, set()).add(identity)
    return {
        category_id: len(identities)
        for category_id, identities in identities_by_category.items()
    }


def _bounded_webp_bytes(image, width, max_bytes=SOURCE_IMAGE_THUMBNAIL_MAX_BYTES):
    """Encode a listing image without allowing a noisy source to exceed the contract."""
    base_width = max(int(width or 64), 64)
    quality_steps = (82, 74, 66, 58, 50, 42, 34)
    scale_steps = (1.0, 0.88, 0.76, 0.64, 0.52, 0.40, 0.30)
    for scale in scale_steps:
        candidate = image.copy()
        candidate.thumbnail(
            (max(64, int(base_width * scale)), max(64, int(base_width * scale))),
            Image.Resampling.LANCZOS,
        )
        for quality in quality_steps:
            encoded = BytesIO()
            candidate.save(encoded, format="WEBP", quality=quality, method=4)
            body = encoded.getvalue()
            if len(body) <= max_bytes:
                return body
    raise ValueError("商品缩略图超过大小限制")


def _catalog_roots(query=None):
    query = query or ProductCatalog.objects.filter(status="active")
    return query.filter(parent__isnull=True).order_by("sort_order", "id")


def _category_representative_images(root_ids):
    root_id_set = set(root_ids)
    images = {}
    media_rows = (
        ProductMedia.objects
        .filter(
            type="image",
            product__status="active",
            product__is_deleted=False,
        )
        .filter(
            Q(product__category_id__in=root_id_set)
            | Q(product__category__parent_id__in=root_id_set)
            | Q(product__category__parent__parent_id__in=root_id_set)
            | Q(product__category__parent__parent__parent_id__in=root_id_set)
        )
        .annotate(
            source_image_priority=Case(
                When(product__product_archive_id__gt=0, then=0),
                default=1,
                output_field=IntegerField(),
            ),
        )
        .order_by("source_image_priority", "product__sort_order", "-product__updated_at", "sort_order", "id")
        .values_list(
            "product__category_id", "product__category__parent_id",
            "product__category__parent__parent_id", "product__category__parent__parent__parent_id", "url",
        )
    )
    for category_id, parent_id, grandparent_id, great_id, url in media_rows.iterator():
        root_id = great_id or grandparent_id or parent_id or category_id
        images.setdefault(root_id, listing_image_url(url))
        if len(images) == len(root_id_set):
            break
    return images


MALL_CATALOG_SCOPES = {"own", "partner", "temp"}
CATALOG_STATUSES = {"active", "inactive"}
CATEGORY_DISPLAY_STEP = Decimal("100")
CATEGORY_DISPLAY_PRECISION = Decimal("0.000001")


def _category_position_id(payload, key):
    value = int_or_none(payload.get(key))
    return value if value and value > 0 else None


def _category_display_order(parent_id, *, before_id=None, after_id=None, current_id=None):
    """Return a stable mall display rank for a category.

    Mall-local categories use decimal ranks so they can be placed between
    archive categories. Archive second- and third-level positions are
    read-only here and reset from the source taxonomy during synchronization.
    """
    siblings_query = Category.objects.select_for_update().filter(parent_id=parent_id)
    if current_id:
        siblings_query = siblings_query.exclude(pk=current_id)
    siblings = list(siblings_query.order_by("display_order", "id"))
    sibling_by_id = {item.id: item for item in siblings}

    target_id = before_id or after_id
    if target_id and target_id not in sibling_by_id:
        raise ApiError("排序目标必须是同一级分类", 422, "INVALID_CATEGORY_POSITION")
    if before_id and after_id:
        raise ApiError("一次只能指定一个排序位置", 422, "INVALID_CATEGORY_POSITION")

    def calculate(items):
        if before_id:
            index = next(index for index, item in enumerate(items) if item.id == before_id)
            lower = items[index - 1].display_order if index else None
            upper = items[index].display_order
            return upper - CATEGORY_DISPLAY_STEP if lower is None else (lower + upper) / 2
        if after_id:
            index = next(index for index, item in enumerate(items) if item.id == after_id)
            lower = items[index].display_order
            upper = items[index + 1].display_order if index + 1 < len(items) else None
            return lower + CATEGORY_DISPLAY_STEP if upper is None else (lower + upper) / 2
        return (items[-1].display_order + CATEGORY_DISPLAY_STEP) if items else CATEGORY_DISPLAY_STEP

    display_order = calculate(siblings)
    # Re-space only when repeated insertions have consumed the six available
    # decimal places.  The current display sequence is retained while ranks
    # are normalized.
    if any(abs(display_order - item.display_order) < CATEGORY_DISPLAY_PRECISION for item in siblings):
        for index, sibling in enumerate(siblings, start=1):
            sibling.display_order = CATEGORY_DISPLAY_STEP * index
        if siblings:
            Category.objects.bulk_update(siblings, fields=["display_order"], batch_size=100)
        display_order = calculate(siblings)
    return display_order


def _payload_display_order(value):
    try:
        return Decimal(str(value)).quantize(CATEGORY_DISPLAY_PRECISION)
    except (InvalidOperation, TypeError, ValueError):
        raise ApiError("展示顺序必须是有效数字", 422, "INVALID_CATEGORY_POSITION")


def _mall_catalog_root():
    root = ProductCatalog.objects.filter(code="mall").first()
    if not root:
        raise ApiError("商城根类目尚未初始化", 409, "MALL_CATALOG_NOT_READY")
    return root


def _mall_catalog_item(root, catalog_id):
    item = ProductCatalog.objects.filter(
        Q(id=catalog_id),
        Q(parent=root) | Q(parent__parent=root) | Q(parent__parent__parent=root),
    ).first()
    if not item:
        raise ApiError("商城类目不存在", 404, "NOT_FOUND")
    return item


def _mall_first_level(root, parent_id, *, require_active=False):
    query = ProductCatalog.objects.filter(id=parent_id, parent=root)
    if require_active:
        query = query.filter(status="active")
    parent = query.first()
    if not parent:
        raise ApiError("一级商城类目不存在或不可用", 422, "INVALID_PARENT_CATALOG")
    return parent


def _mall_second_level(root, parent_id, *, require_active=False):
    query = ProductCatalog.objects.filter(id=parent_id, parent__parent=root)
    if require_active:
        query = query.filter(status="active", parent__status="active")
    parent = query.first()
    if not parent:
        raise ApiError("二级商城类目不存在或不可用", 422, "INVALID_PARENT_CATALOG")
    return parent


def _catalog_status(payload, default="active"):
    status = clean_text(payload.get("status", default), 20) or default
    if status not in CATALOG_STATUSES:
        raise ApiError("类目状态只能是启用或停用", 422)
    return status


def _ensure_unique_catalog_name(parent, name, exclude_id=None):
    query = ProductCatalog.objects.filter(parent=parent, name__iexact=name)
    if exclude_id:
        query = query.exclude(id=exclude_id)
    if query.exists():
        raise ApiError("同一级下已存在同名类目", 409, "DUPLICATE_CATALOG_NAME")


def _mall_catalogs(request, catalog_id=None, impact=False):
    root = _mall_catalog_root()
    if request.method == "GET":
        include_inactive = request.GET.get("include_inactive", "").lower() in {"1", "true", "yes"}
        if catalog_id:
            item = _mall_catalog_item(root, catalog_id)
            if impact:
                product_count = item.products.filter(is_deleted=False).count()
                temp_product_count = TempProduct.objects.filter(target_mall_catalog=item).count()
                child_count = item.children.count()
                total_count = product_count + temp_product_count
                return ok({
                    "product_count": product_count,
                    "temp_product_count": temp_product_count,
                    "child_count": child_count,
                    "total_count": total_count,
                    "requires_migration": total_count > 0,
                    "can_delete": child_count == 0 and total_count == 0,
                })
            return ok(catalog_out(item, include_inactive=include_inactive))
        roots = root.children.all()
        if not include_inactive:
            roots = roots.filter(status="active")
        return ok([
            catalog_out(item, include_inactive=include_inactive)
            for item in roots.order_by("sort_order", "id")
        ])

    payload = body(request)
    if request.method == "POST":
        name = clean_text(payload.get("name"), 100)
        if not name:
            raise ApiError("类目名称不能为空", 422)
        requested_parent_id = int_or_none(payload.get("parent_id"))
        if requested_parent_id is None:
            require_permission(request, "catalog.admin")
            parent = root
        else:
            parent_candidate = ProductCatalog.objects.filter(id=requested_parent_id).first()
            if parent_candidate and parent_candidate.parent_id == root.id:
                require_permission(request, "catalog.admin")
                parent = _mall_first_level(root, requested_parent_id, require_active=True)
            else:
                # Salespeople may add a leaf category while recording a temporary
                # product. Managing top-level and second-level taxonomy remains
                # restricted to catalog administrators.
                require_any_permission(request, "catalog.admin", "temp_product.edit")
                parent = _mall_second_level(root, requested_parent_id, require_active=True)
        if parent == root:
            product_scope = clean_text(payload.get("product_scope") or "own", 30)
            if product_scope not in MALL_CATALOG_SCOPES:
                raise ApiError("商品范围无效", 422)
        else:
            product_scope = parent.product_scope
        _ensure_unique_catalog_name(parent, name)
        status = _catalog_status(payload)
        route_path = "/temp-products" if product_scope == "temp" else "/mall"
        item = ProductCatalog.objects.create(
            name=name,
            code=f"custom-{uuid.uuid4().hex[:10]}",
            parent=parent,
            catalog_kind="custom",
            product_scope=product_scope,
            product_owner="",
            product_type=clean_text(payload.get("product_type") or parent.product_type, 30),
            route_path=route_path,
            sort_order=int(payload.get("sort_order") or 0),
            status=status,
            description=clean_text(payload.get("description"), 500),
        )
        audit(
            request, object_type="product_catalog", object_id=item.id, action="create",
            after=catalog_out(item, nested=False), summary=f"创建商城类目 {item.name}",
        )
        return ok(catalog_out(item), "类目已创建", 201)

    require_permission(request, "catalog.admin")
    item = _mall_catalog_item(root, catalog_id)
    if request.method == "PUT":
        before = catalog_out(item, nested=False)
        is_first_level = item.parent_id == root.id
        if is_first_level:
            parent = root
        else:
            parent_id = int_or_none(payload.get("parent_id")) or item.parent_id
            parent = ProductCatalog.objects.filter(
                Q(id=parent_id, parent=root) | Q(id=parent_id, parent__parent=root),
            ).first()
            if not parent:
                raise ApiError("上级商城类目不存在或不可用", 422, "INVALID_PARENT_CATALOG")
            if parent.status != "active" and parent_id != item.parent_id:
                raise ApiError("上级商城类目不存在或不可用", 422, "INVALID_PARENT_CATALOG")
        name = clean_text(payload.get("name", item.name), 100)
        if not name:
            raise ApiError("类目名称不能为空", 422)
        _ensure_unique_catalog_name(parent, name, item.id)
        item.name = name
        item.parent = parent
        item.product_scope = item.product_scope if is_first_level else parent.product_scope
        if not is_first_level and parent.parent_id != root.id:
            item.product_type = parent.product_type
        item.route_path = "/temp-products" if item.product_scope == "temp" else "/mall"
        item.status = _catalog_status(payload, item.status)
        if "sort_order" in payload:
            item.sort_order = int(payload.get("sort_order") or 0)
        if "description" in payload:
            item.description = clean_text(payload.get("description"), 500)
        item.save()
        audit(
            request, object_type="product_catalog", object_id=item.id, action="update",
            before=before, after=catalog_out(item, nested=False), summary=f"更新商城类目 {item.name}",
        )
        return ok(catalog_out(item), "类目已更新")

    if request.method == "DELETE":
        if item.children.exists():
            raise ApiError("请先删除该类目下的二级类目", 409, "CATEGORY_HAS_CHILDREN")
        product_query = item.products.filter(is_deleted=False)
        temp_product_query = TempProduct.objects.filter(target_mall_catalog=item)
        total_count = product_query.count() + temp_product_query.count()
        target_id = int_or_none(payload.get("target_catalog_id"))
        target = None
        if target_id:
            target = _mall_catalog_item(root, target_id)
            if target.id == item.id or target.parent_id == root.id or target.children.exists():
                raise ApiError("承接类目必须是其他二级商城类目", 422, "INVALID_TARGET_CATALOG")
            if target.status != "active" or target.product_scope != item.product_scope:
                raise ApiError("承接类目必须启用且商品范围一致", 422, "INVALID_TARGET_CATALOG")
        if total_count and not target:
            raise ApiError("该类目仍有关联商品，请先选择承接类目", 409, "CATEGORY_IN_USE")
        before = catalog_out(item, nested=False)
        with transaction.atomic():
            if target:
                product_query.update(mall_catalog=target)
                temp_product_query.update(target_mall_catalog=target)
            item.delete()
        audit(
            request, object_type="product_catalog", object_id=catalog_id, action="delete",
            before=before, summary=f"删除商城类目 {before['name']}",
        )
        return ok({"migrated_count": total_count}, "类目已删除")
    raise ApiError("请求方法不受支持", 405)

@api_view
def categories(request, category_id=None):
    require_any_permission(request, "mall.menu", "product.menu", "catalog.admin", "temp_product.edit", "solution.edit")
    if request.method == "GET":
        local_only = request.GET.get("local_only", "").lower() in {"1", "true", "yes"}
        refresh = request.GET.get("refresh", "").lower() in {"1", "true", "yes"}
        if not local_only:
            try:
                # The category-management page explicitly asks for a fresh
                # archive snapshot. Storefront requests keep the lightweight
                # background refresh behavior to avoid blocking page loads.
                sync_product_catalog(force=refresh, background=not refresh)
            except ProductSourceError as exc:
                logger.warning("Unable to refresh product categories: %s", exc)
        include_inactive = request.GET.get("include_inactive", "").lower() in {"1", "true", "yes"}
        include_pending = request.GET.get("include_pending", "").lower() in {"1", "true", "yes"}
        # The storefront starts from the product domains that are synchronised
        # from the product archive.  Old standalone category trees may remain
        # in the shared category table for historical records, but must not be
        # presented as mall navigation or as configurable mall categories.
        nodes = Category.objects.exclude(source_origin="legacy")
        if not include_pending:
            nodes = nodes.exclude(source_origin="temp_pending")
        if not include_inactive:
            nodes = nodes.filter(status="active")
        else:
            nodes = nodes.exclude(
                parent__isnull=False, source_origin="product_archive",
                status="inactive", mall_status_override="",
            )
        children_by_parent = {}
        roots = []
        for item in nodes.order_by("display_order", "id"):
            if item.parent_id is None and item.source_origin == "product_archive":
                roots.append(item)
            elif item.parent_id is not None:
                children_by_parent.setdefault(item.parent_id, []).append(item)
        product_counts = _storefront_category_counts()
        representative_images = _category_representative_images(item.id for item in roots)
        rows = []
        for item in roots:
            row = category_out(
                item,
                include_inactive=include_inactive,
                include_pending=include_pending,
                product_counts=product_counts,
                children_by_parent=children_by_parent,
            )
            row["category_max_depth"] = 4
            row["image_url"] = representative_images.get(item.id)
            rows.append(row)
        return ok(rows)

    if request.method == "POST":
        payload = body(request)
        parent_id = int_or_none(payload.get("parent_id"))
        if not parent_id:
            require_permission(request, "catalog.admin")
            raise ApiError("请选择二级分类或产品系列作为上级分类", 422, "INVALID_CATEGORY_LEVEL")
        pending = str(payload.get("pending") or "").lower() in {"1", "true", "yes"}
        if pending:
            require_any_permission(request, "catalog.admin", "temp_product.edit")
        else:
            # A category that is immediately effective can only be created in
            # the mall settings by a catalog administrator. Temporary-product
            # editors must explicitly create a pending draft instead.
            require_permission(request, "catalog.admin")
        parent = Category.objects.filter(pk=parent_id, status="active").select_related("parent").first()
        if not parent:
            raise ApiError("上级产品分类不存在或不可用", 422, "INVALID_PARENT_CATEGORY")
        level = len(category_path(parent)) + 1
        if level not in (3, 4):
            raise ApiError("请选择二级分类或产品系列作为上级分类", 422, "INVALID_CATEGORY_LEVEL")
        if level == 4 and parent.source_origin == "temp_pending" and not pending:
            raise ApiError("上级分类尚待审核", 422, "INVALID_PARENT_CATEGORY")
        name = clean_category_name(clean_text(payload.get("name"), 100))
        if not name:
            raise ApiError("分类名称不能为空", 422)
        if Category.objects.filter(parent=parent, name__iexact=name).exists():
            raise ApiError("同一级下已存在同名分类", 409, "DUPLICATE_CATEGORY_NAME")
        with transaction.atomic():
            before_id = _category_position_id(payload, "before_id")
            after_id = _category_position_id(payload, "after_id")
            display_order = _category_display_order(
                parent.id,
                before_id=before_id,
                after_id=after_id,
            )
            sort_order = int(payload.get("sort_order") or 0)
            if not sort_order:
                sort_order = int(display_order)
            item = Category.objects.create(
                name=name,
                parent=parent,
                sort_order=sort_order,
                display_order=display_order,
                # Temporary-product categories remain hidden from mall trees
                # until the conversion review is approved.
                source_origin="temp_pending" if pending else "local",
                status="active",
                description=clean_text(payload.get("description"), 500),
            )
        audit(
            request, object_type="product_category", object_id=item.id, action="create",
            after=category_out(item, nested=False), summary=f"新增{level}级商城本地分类 {item.name}",
        )
        return ok(category_out(item), "产品分类已新增", 201)

    require_permission(request, "catalog.admin")
    if request.method == "DELETE":
        payload = body(request)
        with transaction.atomic():
            item = Category.objects.select_for_update().get(pk=category_id)
            if item.source_origin != "local":
                raise ApiError(
                    "只能删除商城新增分类，产品档案同步分类不可删除",
                    403,
                    "SOURCE_CATEGORY_DELETE_FORBIDDEN",
                )
            if item.parent_id is None:
                raise ApiError(
                    "只能删除产品域下由商城新增的分类",
                    403,
                    "CATEGORY_DELETE_LEVEL_FORBIDDEN",
                )

            is_second_level = item.parent.parent_id is None
            child_categories = list(item.children.select_for_update().all())
            if child_categories and not is_second_level:
                raise ApiError("请先处理该分类下的子分类", 409, "CATEGORY_HAS_CHILDREN")
            if child_categories:
                # Old mall versions allowed a local second-level category to
                # be created with local leaf children. Remove that empty
                # local subtree together; never cascade into archive-synced
                # taxonomy or categories that already carry data.
                if any(child.source_origin != "local" for child in child_categories):
                    raise ApiError(
                        "该二级分类下存在档案同步三级分类，不能删除",
                        409,
                        "CATEGORY_HAS_SOURCE_CHILDREN",
                    )
                if any(child.children.exists() for child in child_categories):
                    raise ApiError("请先处理该分类下的更深层级分类", 409, "CATEGORY_HAS_CHILDREN")

            delete_categories = [item, *child_categories]
            delete_category_ids = [category.id for category in delete_categories]

            products_query = Product.objects.filter(category_id__in=delete_category_ids)
            temp_products_query = TempProduct.objects.filter(target_category_id__in=delete_category_ids)
            product_count = products_query.count()
            temp_product_count = temp_products_query.count()
            if child_categories and (product_count or temp_product_count):
                raise ApiError(
                    "该二级分类或下级三级分类仍有关联商品，请先迁移或删除后再删除",
                    409,
                    "CATEGORY_IN_USE",
                )
            target_id = int_or_none(payload.get("target_category_id"))
            target = None
            if target_id:
                target = Category.objects.filter(
                    pk=target_id,
                    parent_id=item.parent_id,
                    status="active",
                ).exclude(source_origin="temp_pending").first()
                if not target or target.id == item.id:
                    raise ApiError(
                        "承接分类必须是同一上级下的其他启用分类",
                        422,
                        "INVALID_TARGET_CATEGORY",
                    )
            if (product_count or temp_product_count) and not target:
                raise ApiError(
                    "该分类仍有关联商品，请先选择承接分类",
                    409,
                    "CATEGORY_IN_USE",
                )
            before = category_out(item, nested=False)
            if target:
                products_query.update(category=target)
                temp_products_query.update(target_category=target)
            if child_categories:
                Category.objects.filter(id__in=[category.id for category in child_categories]).delete()
            item.delete()
        audit(
            request,
            object_type="product_category",
            object_id=category_id,
            action="delete",
            before=before,
            summary=f"删除商城新增分类 {before['name']}",
        )
        return ok(
            {
                "migrated_count": product_count + temp_product_count,
                "product_count": product_count,
                "temp_product_count": temp_product_count,
                "deleted_category_count": len(delete_categories),
            },
            "产品分类已删除",
        )

    method(request, "PUT")
    payload = body(request)
    synchronized_count = 0
    with transaction.atomic():
        item = Category.objects.select_for_update().get(pk=category_id)
        before = category_out(item, nested=False)
        update_fields = ["updated_at"]
        if "status" in payload:
            item.status = _catalog_status(payload, item.status)
            item.mall_status_override = item.status
            update_fields.extend(["status", "mall_status_override"])

        has_position = any(key in payload for key in ("before_id", "after_id", "display_order", "sort_order"))
        if has_position:
            if item.source_origin == "product_archive" and item.parent_id is not None:
                raise ApiError(
                    "请在产品档案中调整同步分类的顺序",
                    403,
                    "SOURCE_CATEGORY_ORDER_READ_ONLY",
                )
            before_id = _category_position_id(payload, "before_id")
            after_id = _category_position_id(payload, "after_id")
            if before_id or after_id:
                item.display_order = _category_display_order(
                    item.parent_id,
                    before_id=before_id,
                    after_id=after_id,
                    current_id=item.id,
                )
            elif "display_order" in payload:
                item.display_order = _payload_display_order(payload.get("display_order"))
            else:
                item.display_order = Decimal(int(payload.get("sort_order") or 0))
            update_fields.append("display_order")
            if "sort_order" in payload:
                item.sort_order = int(payload.get("sort_order") or 0)
                update_fields.append("sort_order")
        item.save(update_fields=update_fields)
        if "status" in payload:
            descendants = Category.objects.filter(
                Q(parent=item) | Q(parent__parent=item) | Q(parent__parent__parent=item),
            )
            synchronized_count = descendants.exclude(status=item.status).count()
            descendants.update(
                status=item.status,
                mall_status_override=item.status,
                updated_at=timezone.now(),
            )
        summary = f"更新产品分类商城展示 {item.name}"
        if synchronized_count:
            action_label = "显示" if item.status == "active" else "隐藏"
            summary += f"，同步{action_label} {synchronized_count} 个下级分类"
        audit(
            request, object_type="product_category", object_id=item.id, action="update",
            before=before, after=category_out(item, nested=False), summary=summary,
        )
    return ok(category_out(item), "商城展示配置已更新")


@api_view
def catalogs(request, catalog_id=None, mall_categories=False, impact=False):
    user = current_user(request)
    if mall_categories:
        return _mall_catalogs(request, catalog_id=catalog_id, impact=impact)
    if request.method == "GET":
        if catalog_id:
            item = ProductCatalog.objects.get(pk=catalog_id)
            if impact:
                return ok({
                    "product_count": item.products.filter(is_deleted=False).count(),
                    "child_count": item.children.count(),
                    "can_delete": not item.products.filter(is_deleted=False).exists() and not item.children.exists(),
                })
            return ok(catalog_out(item))
        query = ProductCatalog.objects.filter(status="active")
        if mall_categories:
            root = query.filter(code="mall").first()
            roots = root.children.all() if root else _catalog_roots(query)
        else:
            roots = _catalog_roots(query)
        return ok([catalog_out(item) for item in roots])

    require_permission(request, "product.admin")
    payload = body(request)
    if request.method == "POST":
        name = clean_text(payload.get("name"), 100)
        if not name:
            raise ApiError("类目名称不能为空", 422)
        code = clean_text(payload.get("code") or f"custom-{uuid.uuid4().hex[:10]}", 100)
        item = ProductCatalog.objects.create(
            name=name,
            code=code,
            parent_id=int_or_none(payload.get("parent_id")),
            catalog_kind=payload.get("catalog_kind", "custom"),
            product_scope=payload.get("product_scope", "own"),
            product_owner=payload.get("product_owner", ""),
            product_type=payload.get("product_type", ""),
            route_path=payload.get("route_path", "/mall"),
            route_query=payload.get("route_query", ""),
            sort_order=int(payload.get("sort_order") or 0),
            description=payload.get("description", ""),
        )
        return ok(catalog_out(item), "类目已创建", 201)
    item = ProductCatalog.objects.get(pk=catalog_id)
    if request.method == "PUT":
        for field in (
            "name", "code", "catalog_kind", "product_scope", "product_owner", "product_type", "route_path",
            "route_query", "status", "description",
        ):
            if field in payload:
                setattr(item, field, str(payload[field] or "").strip())
        if "parent_id" in payload:
            parent_id = int_or_none(payload["parent_id"])
            if parent_id == item.id:
                raise ApiError("类目不能把自己设为上级", 422)
            item.parent_id = parent_id
        if "sort_order" in payload:
            item.sort_order = int(payload["sort_order"] or 0)
        item.save()
        return ok(catalog_out(item), "类目已更新")
    if request.method == "DELETE":
        if item.children.exists() or item.products.filter(is_deleted=False).exists():
            raise ApiError("类目仍有下级类目或商品，不能删除", 409, "CATEGORY_IN_USE")
        item.delete()
        return ok(None, "类目已删除")
    raise ApiError("请求方法不受支持", 405)


def _set_product_relations(product, payload):
    media = payload.get("media")
    if isinstance(media, list):
        product.media.all().delete()
        ProductMedia.objects.bulk_create([
            ProductMedia(
                product=product,
                type=str(item.get("type") or "image"),
                url=str(item.get("url") or "")[:500],
                filename=str(item.get("filename") or "")[:200],
                size=int_or_none(item.get("size")),
                sort_order=int(item.get("sort_order") or index),
            ) for index, item in enumerate(media) if item.get("url")
        ])
    attributes = payload.get("attributes")
    if isinstance(attributes, list):
        product.attributes.all().delete()
        ProductAttribute.objects.bulk_create([
            ProductAttribute(
                product=product,
                attr_key=clean_text(item.get("attr_key") or item.get("key"), 100),
                attr_value=clean_text(item.get("attr_value") or item.get("value"), 500),
                attr_group=clean_text(item.get("attr_group") or item.get("group"), 100),
                sort_order=int(item.get("sort_order") or index),
            ) for index, item in enumerate(attributes) if item.get("attr_key") or item.get("key")
        ])


def _default_product_category():
    category = Category.objects.filter(name="未分类").first()
    if category:
        return category
    category = Category.objects.filter(status="active").order_by("id").first()
    return category or Category.objects.create(name="未分类", sort_order=999)


def _apply_product(product, payload):
    for field in PRODUCT_FIELDS:
        if field in payload:
            value = payload[field]
            if field == "sort_order":
                value = int(value or 0)
            elif field in {"name", "sku"}:
                value = clean_text(value, 200 if field == "name" else 100) or (None if field == "sku" else "")
            else:
                value = str(value or "")
            setattr(product, field, value)
    if "category_id" in payload:
        product.category_id = int_or_none(payload["category_id"]) or _default_product_category().id
    if "mall_catalog_id" in payload:
        product.mall_catalog_id = int_or_none(payload["mall_catalog_id"])
    for field in ("guide_price", "cost_price"):
        if field in payload:
            setattr(product, field, decimal_or_none(payload[field]))
    if "customization_config" in payload:
        product.customization_config = json_value(payload["customization_config"], None)
    if not product.name:
        raise ApiError("商品名称不能为空", 422)


def _product_summary_rows(query):
    return (
        query.prefetch_related(None)
        .only(
            *PRODUCT_SUMMARY_FIELDS,
            "category__name", "category__display_order",
            "category__parent__name", "category__parent__display_order",
            "category__parent__parent__name", "category__parent__parent__display_order",
            "category__parent__parent__parent__name", "category__parent__parent__parent__display_order",
            "mall_catalog__name",
        )
        .prefetch_related(Prefetch(
            "media",
            queryset=ProductMedia.objects.filter(type="image").only(
                "id", "product_id", "type", "url", "sort_order",
            ).order_by("sort_order", "id"),
            to_attr="listing_media",
        ))
    )


@api_view
def product_options(request):
    method(request, "GET")
    user = require_any_permission(request, "mall.menu", "product.menu", "product.edit", "solution.edit")
    raw = request.GET.get("product_archive_ids", "")
    if not raw or len(raw) > MAX_OPTION_PRODUCT_IDS * 20:
        raise ApiError("请选择 1 至 100 个有效的档案产品编号", 422, "INVALID_OPTION_PRODUCT_IDS")
    parts = raw.split(",")
    if len(parts) > MAX_OPTION_PRODUCT_IDS or any(
        not part.isascii() or not part.isdecimal() or len(part) > 19
        for part in parts
    ):
        raise ApiError("请选择 1 至 100 个有效的档案产品编号", 422, "INVALID_OPTION_PRODUCT_IDS")
    ids = dict.fromkeys(int(part) for part in parts)
    if any(not 0 < product_id <= MAX_ARCHIVE_PRODUCT_ID for product_id in ids):
        raise ApiError("请选择 1 至 100 个有效的档案产品编号", 422, "INVALID_OPTION_PRODUCT_IDS")

    price_preference, configured = user_price_preference(user)
    rows = _product_summary_rows(Product.objects.filter(
        product_archive_id__in=ids, is_deleted=False,
        is_discount=False, is_custom_product=False,
    ).select_related(*PRODUCT_CATEGORY_RELATIONS).order_by("id"))
    by_archive_id = {row.product_archive_id: row for row in rows}
    response = ok([
        product_summary_out(by_archive_id[product_id], price_preference, configured)
        for product_id in ids if product_id in by_archive_id
    ])
    response["Cache-Control"] = "private, no-store"
    return response


@api_view
def products(request, product_id=None, action=None):
    user = require_any_permission(request, "mall.menu", "product.menu", "product.edit", "solution.edit")
    price_preference, price_preference_configured = user_price_preference(user)
    visible_sensitive_fields = {"*"} if user.can_use_system_admin else set(permission_codes(user))
    if request.method == "PUT" and action == "status":
        require_permission(request, "product.admin")
        product = Product.objects.select_related("category", "mall_catalog").prefetch_related("media", "attributes").filter(
            pk=product_id,
            is_deleted=False,
        ).first()
        if not product:
            raise ApiError("商品不存在", 404, "NOT_FOUND")
        if product.product_archive_id is not None:
            raise ApiError("产品档案同步商品请在产品模块维护", 405, "PRODUCT_READ_ONLY")
        payload = body(request)
        status = str(payload.get("status") or "").strip().lower()
        if status not in LOCAL_PRODUCT_STATUSES:
            raise ApiError("本地商品状态无效", 422, "INVALID_PRODUCT_STATUS")
        before = product_out(product, detail=True, show_sensitive=visible_sensitive_fields)
        product.status = status
        product.save(update_fields=["status", "updated_at"])
        after = product_out(product, detail=True, show_sensitive=visible_sensitive_fields)
        action_label = "上架" if status == "active" else "下架" if status == "inactive" else "保存草稿"
        audit(
            request,
            object_type="product",
            object_id=product.id,
            action="update",
            before=before,
            after=after,
            summary=f"{action_label}商品 {product.name}",
        )
        return ok(product_out(product, detail=True, show_sensitive=visible_sensitive_fields), f"商品已{action_label}")
    if request.method == "GET":
        local_only = request.GET.get("local_only", "").lower() in {"1", "true", "yes"}
        discount_only = request.GET.get("discount", "").lower() in {"1", "true", "yes"}
        custom_only = request.GET.get("custom", "").lower() in {"1", "true", "yes"}
        if discount_only and custom_only:
            raise ApiError("商品类型筛选无效", 422, "INVALID_PRODUCT_TYPE")
        local_special_only = discount_only or custom_only
        archive_product_id_param = request.GET.get("product_archive_id", "").strip()
        archive_product_id = int_or_none(archive_product_id_param)
        product_syncing = False
        # The converted-product workspace is independent of the product archive.
        # Avoid starting a remote catalog refresh when it only needs local rows.
        # An archive-id lookup reads the already-synced local snapshot and does
        # not need to trigger another remote refresh for every option row.
        if not local_only and not local_special_only and not archive_product_id_param:
            try:
                refresh_catalog = request.GET.get("refresh_catalog", "").lower() in {"1", "true", "yes"}
                sync_result = sync_product_catalog(force=refresh_catalog, background=True)
                if isinstance(sync_result, tuple):
                    _, product_syncing = sync_result
            except ProductSourceError as exc:
                logger.warning("Unable to refresh product archive snapshot: %s", exc)
        query = Product.objects.filter(is_deleted=False).select_related(
            *PRODUCT_CATEGORY_RELATIONS,
        ).prefetch_related("media", "attributes")
        if local_only:
            query = query.filter(
                product_archive_id__isnull=True,
                is_discount=False,
                is_custom_product=False,
            )
        if request.GET.get("source_only", "").lower() in {"1", "true", "yes"}:
            query = query.filter(product_archive_id__isnull=False)
        if archive_product_id_param:
            query = query.filter(product_archive_id=archive_product_id) if archive_product_id is not None else query.none()
        if not product_id:
            if discount_only:
                query = query.filter(is_discount=True, is_custom_product=False, status="active")
            elif custom_only:
                query = query.filter(is_discount=False, is_custom_product=True, status="active")
            else:
                query = query.filter(is_discount=False, is_custom_product=False)
        if product_id:
            return ok(product_out(
                query.get(pk=product_id),
                detail=True,
                show_sensitive=visible_sensitive_fields,
                price_preference=price_preference,
                price_preference_configured=price_preference_configured,
            ))
        storefront_request = request.GET.get("mall_visible", "").lower() in {"1", "true", "yes"} and not local_only
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            query = filter_queryset_search(
                query,
                keyword,
                ("name", "full_name", "kingdee_code", "sku", "brand", "model"),
                allow_typos=not storefront_request,
            )
        price_context_request = storefront_request or request.GET.get("mall_price_context", "").lower() in {"1", "true", "yes"}
        mall_listing = storefront_request and not local_special_only
        for key in ("status", "brand"):
            value = request.GET.get(key, "").strip()
            if value:
                if key == "status" and value == "active" and mall_listing:
                    query = query.filter(_storefront_product_visibility())
                else:
                    query = query.filter(**{key: value})
        if request.GET.get("category_id") and not local_special_only:
            category_id = request.GET["category_id"]
            query = query.filter(
                Q(category_id=category_id)
                | Q(category__parent_id=category_id)
                | Q(category__parent__parent_id=category_id)
                | Q(category__parent__parent__parent_id=category_id)
            )
        if request.GET.get("mall_catalog_id"):
            query = query.filter(mall_catalog_id=request.GET["mall_catalog_id"])
        # The storefront normally hides products under a disabled mall
        # category. Product-detail option pickers may explicitly request
        # active accessory products from a disabled category (for example,
        # lectern accessories hidden from the top-level mall navigation).
        # Keep this opt-in so regular mall listings and solution pickers retain
        # the category visibility rule.
        allow_inactive_categories = request.GET.get("include_inactive_categories", "").lower() in {"1", "true", "yes"}
        if request.GET.get("mall_visible", "").lower() in {"1", "true", "yes"} and not local_special_only and not allow_inactive_categories:
            query = query.filter(category__status="active").filter(
                Q(category__parent__isnull=True) | Q(category__parent__status="active")
            ).filter(
                Q(category__parent__parent__isnull=True)
                | Q(category__parent__parent__status="active")
            ).filter(
                Q(category__parent__parent__parent__isnull=True)
                | Q(category__parent__parent__parent__status="active")
            )
        # Storefront responses contain only sellable products. Admin/product
        # management views still receive drafts and inactive rows, but an
        # inactive archive placeholder must never appear beside its canonical
        # product or commodity card.
        if mall_listing:
            query = query.filter(_storefront_product_visibility())
            # The self-made storefront represents commodities. Archive
            # products that have not been assigned to one are still available
            # to explicit accessory lookups, but must not appear as standalone
            # cards even when the storefront is showing all categories or a
            # cross-category keyword search.
            include_unbound = request.GET.get("include_unbound", "").lower() in {"1", "true", "yes"}
            if not include_unbound:
                query = query.exclude(
                    _self_made_product_category_filter()
                    & Q(commodity_info__id__isnull=True)
                )
                if request.GET.get("commodity_only", "").lower() in {"1", "true", "yes"}:
                    query = query.filter(commodity_info__id__isnull=False)
        scope = request.GET.get("product_scope", "").strip()
        product_type = request.GET.get("product_type", "").strip()
        owner = request.GET.get("product_owner", "").strip()
        if scope:
            query = query.filter(Q(mall_catalog__product_scope=scope) | Q(tags__icontains=scope))
        if product_type:
            query = query.filter(Q(mall_catalog__product_type=product_type) | Q(tags__icontains=product_type))
        if owner:
            query = query.filter(Q(mall_catalog__product_owner=owner) | Q(tags__icontains=owner))
        # Mall listings use the same deterministic business order everywhere:
        # secondary category, tertiary category, formal name, A1 price and
        # model. A user-selected price order intentionally takes precedence
        # over that business order and is applied before pagination, so it
        # sorts the complete result set rather than only the visible page.
        # Keep empty numeric values at the end and use id as a stable tie-break.
        price_order = request.GET.get("price_order", "").strip().lower()
        if price_order not in {"asc", "desc"}:
            query = query.order_by(
                Case(When(category__parent__parent__parent_id__isnull=False, then=F("category__parent__parent__display_order")),
                     default=F("category__parent__display_order")).asc(nulls_last=True),
                Case(When(category__parent__parent__parent_id__isnull=False, then=F("category__parent__display_order")),
                     default=F("category__display_order")).asc(nulls_last=True),
                Case(When(category__parent__parent__parent_id__isnull=False, then=F("category__display_order"))).asc(nulls_first=True),
                "full_name",
                F("a1_price").desc(nulls_last=True),
                F("model").desc(nulls_last=True),
                "id",
            )
        elif storefront_request:
            # The personal display price includes both a percentage and an A1
            # floor, so database ordering by a single archive field is not
            # equivalent. The storefront groups before pagination below and
            # sorts those concrete rows by the same calculator used for output.
            query = query.order_by("full_name", F("model").desc(nulls_last=True), "id")
        elif price_order == "asc":
            query = query.order_by(F("guide_price").asc(nulls_last=True), "full_name", "id")
        else:
            query = query.order_by(F("guide_price").desc(nulls_last=True), "full_name", "id")
        page = max(int(request.GET.get("page", 1)), 1)
        page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
        summary_view = request.GET.get("view", "").strip().lower() == "summary"
        if mall_listing:
            # A commodity is one storefront card, while its unbound products
            # outside self-made equipment remain individual cards. Group before
            # pagination so a commodity cannot be split across pages or shown
            # twice.
            all_rows = list(query.prefetch_related("media"))
            commodity_rows = {}
            for row in all_rows:
                info = row.commodity_info if isinstance(row.commodity_info, dict) else None
                commodity_id = info.get("id") if info else None
                if commodity_id:
                    commodity_rows.setdefault(str(commodity_id), []).append(row)
            grouped = []
            emitted_commodities = set()
            for row in all_rows:
                info = row.commodity_info if isinstance(row.commodity_info, dict) else None
                commodity_id = str(info.get("id")) if info and info.get("id") else None
                if not commodity_id:
                    grouped.append(row)
                    continue
                if commodity_id in emitted_commodities:
                    continue
                emitted_commodities.add(commodity_id)
                card = commodity_card_out(
                    commodity_rows[commodity_id],
                    price_preference,
                    price_preference_configured,
                )
                if card:
                    grouped.append(card)
            if price_order in {"asc", "desc"}:
                def storefront_price(item):
                    if isinstance(item, dict):
                        value = item.get("display_price")
                    else:
                        value = price_preference_sort_key(item, price_preference)
                    return Decimal(str(value)) if value is not None else Decimal("0")

                priced = [item for item in grouped if (
                    item.get("display_price") if isinstance(item, dict)
                    else price_preference_sort_key(item, price_preference)
                ) is not None]
                unpriced = [item for item in grouped if item not in priced]
                priced.sort(key=storefront_price, reverse=price_order == "desc")
                grouped = [*priced, *unpriced]
            total = len(grouped)
            page_query = grouped[(page - 1) * page_size:page * page_size]
        elif storefront_request and price_order in {"asc", "desc"}:
            priced_rows = []
            unpriced_rows = []
            for row in query.prefetch_related("media"):
                price = price_preference_sort_key(row, price_preference)
                (priced_rows if price is not None else unpriced_rows).append(row)
            priced_rows.sort(
                key=lambda row: price_preference_sort_key(row, price_preference),
                reverse=price_order == "desc",
            )
            ordered_rows = [*priced_rows, *unpriced_rows]
            total = len(ordered_rows)
            page_query = ordered_rows[(page - 1) * page_size:page * page_size]
        else:
            total = query.count()
            page_query = query[(page - 1) * page_size:page * page_size]
        if mall_listing:
            items = [
                item if isinstance(item, dict) else product_summary_out(
                    item,
                    price_preference,
                    price_preference_configured,
                )
                for item in page_query
            ]
            return ok({
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "syncing": product_syncing,
            })
        if summary_view:
            items = [product_summary_out(
                item,
                price_preference if price_context_request else None,
                price_preference_configured,
            ) for item in _product_summary_rows(page_query)]
        else:
            items = [product_out(item, show_sensitive=visible_sensitive_fields) for item in page_query]
        return ok({
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "syncing": product_syncing,
        })

    raise ApiError("正式商品由产品模块同步，不支持在商城中新增、编辑或删除", 405, "PRODUCT_READ_ONLY")


LOCAL_SPECIAL_PRODUCT_FIELDS = (
    "name", "full_name", "kingdee_code", "lifecycle", "packaging_method", "configuration_info",
    "sku", "model", "brand", "unit", "supplier", "purchase_cycle", "tags",
    "usage_guide", "description", "specs", "internal_remark",
)


LOCAL_SPECIAL_PRODUCT_CONFIG = {
    "discount": {
        "label": "折扣商品",
        "flag_field": "is_discount",
        "other_flag_field": "is_custom_product",
        "origin_field": "discount_origin_product",
        "other_origin_field": "custom_origin_product",
        "sku_prefix": "DISCOUNT",
    },
    "custom": {
        "label": "定制商品",
        "flag_field": "is_custom_product",
        "other_flag_field": "is_discount",
        "origin_field": "custom_origin_product",
        "other_origin_field": "discount_origin_product",
        "sku_prefix": "CUSTOM",
    },
}


def _local_special_product_config(kind):
    try:
        return LOCAL_SPECIAL_PRODUCT_CONFIG[kind]
    except KeyError as exc:
        raise ValueError(f"Unsupported local product kind: {kind}") from exc


def _local_product_sku(prefix, candidate, product_archive_id=None, exclude_id=None):
    value = clean_text(candidate, 100)
    query = Product.objects.filter(sku=value) if value else Product.objects.none()
    if exclude_id:
        query = query.exclude(pk=exclude_id)
    if value and not query.exists():
        return value
    if product_archive_id:
        base = f"{prefix}-{product_archive_id}"
        suffix = 0
        while True:
            candidate_value = f"{base}-{suffix}" if suffix else base
            query = Product.objects.filter(sku=candidate_value)
            if exclude_id:
                query = query.exclude(pk=exclude_id)
            if not query.exists():
                return candidate_value
            suffix += 1
    return None


def _copy_local_product_from_archive(source, user, kind):
    config = _local_special_product_config(kind)
    existing = Product.objects.filter(**{
        config["flag_field"]: True,
        config["other_flag_field"]: False,
        config["origin_field"]: source,
        "is_deleted": False,
    }).first()
    if existing:
        return existing, False
    category = source.category or _default_product_category()
    product_values = {
        "product_archive_id": None,
        "sku": _local_product_sku(config["sku_prefix"], source.sku, source.id),
        "name": source.name,
        "full_name": source.full_name or source.name,
        "kingdee_code": source.kingdee_code,
        "lifecycle": source.lifecycle,
        "packaging_method": source.packaging_method,
        "configuration_info": source.configuration_info,
        "category": category,
        "mall_catalog": source.mall_catalog,
        "brand": source.brand,
        "model": source.model,
        "description": source.description,
        "usage_guide": source.usage_guide,
        "specs": source.specs,
        "archive_parameters": source.archive_parameters or [],
        "unit": source.unit or "台",
        "guide_price": source.guide_price,
        "cost_price": source.cost_price,
        "a1_price": source.a1_price,
        "a0_price": source.a0_price,
        "bom_price": source.bom_price,
        "salesperson_price": source.salesperson_price,
        "dealer_price": source.dealer_price,
        "budget_price": source.budget_price,
        "market_reference_price": source.market_reference_price,
        "supplier": source.supplier,
        "purchase_cycle": source.purchase_cycle,
        "internal_remark": source.internal_remark,
        "customization_config": source.customization_config,
        "tags": source.tags,
        "status": "active",
        "created_by": user,
    }
    product_values[config["flag_field"]] = True
    product_values[config["other_flag_field"]] = False
    product_values[config["origin_field"]] = source
    product = Product.objects.create(**product_values)
    ProductMedia.objects.bulk_create([
        ProductMedia(product=product, type=media.type, url=media.url, filename=media.filename, size=media.size, sort_order=media.sort_order)
        for media in source.media.all()
    ])
    ProductAttribute.objects.bulk_create([
        ProductAttribute(product=product, attr_key=attr.attr_key, attr_value=attr.attr_value, attr_group=attr.attr_group, sort_order=attr.sort_order)
        for attr in source.attributes.all()
    ])
    return product, True


def _apply_local_product(product, payload, *, user, kind):
    from .solution_a1_prices import check_temp_a1
    check_temp_a1(user, payload, product if product.pk else None)
    config = _local_special_product_config(kind)
    for field in LOCAL_SPECIAL_PRODUCT_FIELDS:
        if field in payload:
            value = payload[field]
            if field == "sku":
                value = clean_text(value, 100)
            elif field == "name":
                value = clean_text(value, 200)
            else:
                value = str(value or "").strip()
            setattr(product, field, value)
    if "target_category_id" in payload or "category_id" in payload:
        category_id = int_or_none(payload.get("target_category_id", payload.get("category_id")))
        if category_id:
            product.category_id = category_id
    if "target_mall_catalog_id" in payload or "mall_catalog_id" in payload:
        product.mall_catalog_id = int_or_none(payload.get("target_mall_catalog_id", payload.get("mall_catalog_id")))
    for field in ("guide_price", "cost_price"):
        if field in payload:
            setattr(product, field, decimal_or_none(payload[field]))
    if "archive_parameters" in payload:
        product.archive_parameters = json_value(payload["archive_parameters"], [])
    if "customization_config" in payload:
        product.customization_config = json_value(payload["customization_config"], None)
    if "status" in payload:
        status = str(payload.get("status") or "").strip().lower()
        if status not in LOCAL_PRODUCT_STATUSES:
            raise ApiError(f"{config['label']}状态无效", 422, "INVALID_PRODUCT_STATUS")
        product.status = status
    if "image_url" in payload:
        image_urls_value = payload["image_url"]
        if isinstance(image_urls_value, list):
            image_urls_value = json.dumps(image_urls_value, ensure_ascii=False)
        product._local_product_image_url = str(image_urls_value or "")
    if not product.name:
        raise ApiError("商品名称不能为空", 422)
    setattr(product, config["flag_field"], True)
    setattr(product, config["other_flag_field"], False)
    setattr(product, config["other_origin_field"], None)
    # Local special products are intentionally outside the archive taxonomy. The
    # model still requires a category for legacy relations, so keep them in
    # the hidden fallback category while the mall listing ignores taxonomy.
    if not product.category_id:
        product.category = _default_product_category()
    product.product_archive_id = None
    product.kingdee_code = ""
    if "sku" in payload:
        product.sku = _local_product_sku(config["sku_prefix"], product.sku, exclude_id=product.id)
    product.created_by = product.created_by or user


def _local_products(request, product_id=None, action=None, *, kind):
    config = _local_special_product_config(kind)
    label = config["label"]
    user = current_user(request)
    require_permission(request, "product.admin")
    query = Product.objects.filter(**{
        config["flag_field"]: True,
        config["other_flag_field"]: False,
        "is_deleted": False,
    }).select_related(
        "category", "category__parent", "category__parent__parent", "category__parent__parent__parent", "mall_catalog", config["origin_field"],
    ).prefetch_related("media", "attributes")
    if request.method == "GET":
        if action == "source-options":
            source_query = Product.objects.filter(
                product_archive_id__isnull=False, is_deleted=False,
            ).select_related("category").prefetch_related("media")
            # Discount products are clearance copies of retired archive
            # products. Custom products may start from any archive product and
            # then evolve independently inside the mall.
            if kind == "discount":
                source_query = source_query.filter(status="inactive")
            keyword = request.GET.get("keyword", "").strip()
            if keyword:
                source_query = filter_queryset_search(source_query, keyword, ("name", "full_name", "sku", "brand", "model"))
            category_id = int_or_none(request.GET.get("category_id"))
            if category_id:
                source_query = source_query.filter(
                    Q(category_id=category_id)
                    | Q(category__parent_id=category_id)
                    | Q(category__parent__parent_id=category_id)
                    | Q(category__parent__parent__parent_id=category_id)
                )
            page = max(int(request.GET.get("page", 1)), 1)
            page_size = min(max(int(request.GET.get("page_size", 30)), 1), 100)
            total = source_query.count()
            page_rows = list(source_query.order_by("full_name", "model", "id")[(page - 1) * page_size:page * page_size])
            imported_by_source_id = dict(Product.objects.filter(**{
                config["flag_field"]: True,
                config["other_flag_field"]: False,
                "is_deleted": False,
            }).exclude(**{
                f"{config['origin_field']}_id": None,
            }).values_list(
                f"{config['origin_field']}_id", "id",
            ))
            items = []
            for source in page_rows:
                row = product_out(source, show_sensitive={"*"})
                row["already_imported"] = source.id in imported_by_source_id
                row["imported_product_id"] = imported_by_source_id.get(source.id)
                items.append(row)
            return ok({"items": items, "total": total, "page": page, "page_size": page_size})
        if product_id:
            item = query.filter(pk=product_id).first()
            if not item:
                raise ApiError(f"{label}不存在", 404, "NOT_FOUND")
            return ok(product_out(item, detail=True, show_sensitive={"*"}))
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            query = filter_queryset_search(query, keyword, ("name", "full_name", "sku", "brand", "model", "category__name", "category__parent__name", "category__parent__parent__name", "category__parent__parent__parent__name"))
        status = request.GET.get("status", "").strip()
        if status:
            query = query.filter(status=status)
        page = max(int(request.GET.get("page", 1)), 1)
        page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
        total = query.count()
        items = [product_out(item, detail=True, show_sensitive={"*"}) for item in query.order_by("-updated_at", "id")[(page - 1) * page_size:page * page_size]]
        return ok({"items": items, "total": total, "page": page, "page_size": page_size})
    if request.method == "POST" and not product_id:
        payload = body(request)
        source_id = int_or_none(payload.get("product_archive_id"))
        if source_id:
            source_query = Product.objects.filter(product_archive_id=source_id, is_deleted=False)
            if kind == "discount":
                source_query = source_query.filter(status="inactive")
            with transaction.atomic():
                source = source_query.select_for_update().prefetch_related("media", "attributes").first()
                if not source:
                    message = "淘汰产品不存在或当前不是淘汰状态" if kind == "discount" else "产品档案商品不存在"
                    raise ApiError(message, 422, "INVALID_SOURCE_PRODUCT")
                product, created = _copy_local_product_from_archive(source, user, kind)
            message = f"已加入{label}" if created else f"该产品已在{label}中"
            return ok(product_out(product, detail=True, show_sensitive={"*"}), message, 201 if created else 200)
        product = Product(status="active", created_by=user, **{config["flag_field"]: True})
        _apply_local_product(product, payload, user=user, kind=kind)
        with transaction.atomic():
            product.save()
            if product.cost_price is not None:
                audit(request, object_type="product", object_id=product.pk, action="update_a1",
                      before={"cost_price": None}, after={"cost_price": str(product.cost_price)}, summary=f"新增{label} A1 核价")
        image_urls_value = getattr(product, "_local_product_image_url", "")
        if image_urls_value:
            ProductMedia.objects.filter(product=product).delete()
            ProductMedia.objects.bulk_create([ProductMedia(product=product, type="image", url=url, sort_order=index) for index, url in enumerate(image_urls(image_urls_value))])
        return ok(product_out(product, detail=True, show_sensitive={"*"}), f"{label}已创建", 201)
    item = query.filter(pk=product_id).first()
    if not item:
        raise ApiError(f"{label}不存在", 404, "NOT_FOUND")
    if request.method == "PUT":
        payload = body(request)
        with transaction.atomic():
            item = Product.objects.select_for_update().get(pk=item.pk)
            previous_cost = item.cost_price
            _apply_local_product(item, payload, user=user, kind=kind)
            item.save()
            if previous_cost != item.cost_price:
                audit(request, object_type="product", object_id=item.pk, action="update_a1",
                      before={"cost_price": str(previous_cost) if previous_cost is not None else None},
                      after={"cost_price": str(item.cost_price) if item.cost_price is not None else None}, summary=f"修改{label} A1 核价")
        image_urls_value = getattr(item, "_local_product_image_url", None)
        if image_urls_value is not None:
            ProductMedia.objects.filter(product=item).delete()
            ProductMedia.objects.bulk_create([ProductMedia(product=item, type="image", url=url, sort_order=index) for index, url in enumerate(image_urls(image_urls_value))])
        return ok(product_out(item, detail=True, show_sensitive={"*"}), f"{label}已更新")
    if request.method == "DELETE":
        item.is_deleted = True
        item.status = "inactive"
        item.save(update_fields=["is_deleted", "status", "updated_at"])
        return ok(None, f"{label}已删除")
    raise ApiError("请求方法不受支持", 405)


@api_view
def discount_products(request, product_id=None, action=None):
    return _local_products(request, product_id, action, kind="discount")


@api_view
def custom_products(request, product_id=None, action=None):
    return _local_products(request, product_id, action, kind="custom")


def _store_image_cache(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary_path.write_bytes(data)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _cached_product_image_response(path, content_type, *, head=False, stream=False):
    if stream and not head:
        response = FileResponse(path.open("rb"), content_type=content_type)
    else:
        response = HttpResponse(b"" if head else path.read_bytes(), content_type=content_type)
    response["Content-Length"] = str(path.stat().st_size)
    response["Cache-Control"] = "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view
def product_archive_image(request, product_archive_id):
    current_user(request)
    method(request, "GET", "HEAD")
    product = Product.objects.filter(
        product_archive_id=product_archive_id,
        is_deleted=False,
    ).only("id", "product_archive_id", "archive_updated_at", "updated_at").first()
    if product is None:
        raise ApiError("商品图片不存在", 404, "NOT_FOUND")
    width = request.GET.get("width")
    try:
        width = int(width) if width else None
    except (TypeError, ValueError):
        width = None
    width = min(max(width, 64), 640) if width else None
    slot = str(request.GET.get("slot") or "cover").strip().lower() or "cover"
    variant = str(request.GET.get("variant") or ("thumbnail" if width else "preview")).lower()
    if variant not in {"thumbnail", "original", *PRODUCT_IMAGE_DERIVATIVES}:
        raise ApiError("商品图片规格无效", 400, "INVALID_IMAGE_VARIANT")
    # Lists and thumbnail strips keep the cheap archive thumbnail path.
    if width:
        variant = "thumbnail"
    requested_revision = str(request.GET.get("revision") or "").strip()
    version = product.archive_updated_at or product.updated_at
    version_text = requested_revision or (version.isoformat() if version else "current")
    cache_key = hashlib.sha1(
        f"{PRODUCT_IMAGE_CACHE_VERSION}:{product.product_archive_id}:{slot}:{version_text}".encode()
    ).hexdigest()[:20]
    image_root = Path(settings.MEDIA_ROOT) / "products"
    cache_path = (
        image_root / "source-thumbnails" / f"{cache_key}-{width}.webp"
        if width else image_root / "source-previews" / f"{cache_key}-{variant}.jpg"
    )
    is_original = variant == "original"
    if is_original:
        cache_path = image_root / "source-originals" / f"{cache_key}.image"
    mime_path = cache_path.with_suffix(".mime")
    if cache_path.is_file() and (not is_original or mime_path.is_file()):
        return _cached_product_image_response(
            cache_path,
            mime_path.read_text() if is_original else "image/webp" if width else "image/jpeg",
            head=request.method == "HEAD", stream=is_original,
        )
    if is_original:
        try:
            if request.method == "HEAD":
                source = request_product_image(product_archive_id, method="HEAD", variant="original", slot=slot)
                response = HttpResponse(content_type=source["content_type"])
                if source["content_length"] is not None:
                    response["Content-Length"] = source["content_length"]
                response["Cache-Control"] = "private, max-age=86400"
                response["X-Content-Type-Options"] = "nosniff"
                return response
            with product_image_cache_lock(cache_path.with_suffix(".lock")):
                if not (cache_path.is_file() and mime_path.is_file()):
                    source = request_product_image(product_archive_id, variant="original", slot=slot)
                    # Keep the exact uploaded bytes and MIME type; no resizing,
                    # recompression or server-side full-resolution decoding.
                    _store_image_cache(cache_path, source["body"])
                    _store_image_cache(mime_path, source["content_type"].encode("utf-8"))
                return _cached_product_image_response(
                    cache_path, mime_path.read_text(), stream=True,
                )
        except (ProductSourceError, OSError, ValueError) as exc:
            logger.warning("Unable to proxy original product image %s: %s", product_archive_id, exc)
            raise ApiError("商品图片暂时不可用", 502, "PRODUCT_IMAGE_UNAVAILABLE") from exc
    if variant in PRODUCT_IMAGE_DERIVATIVES:
        # An uncached HEAD must not download or decode an original. The final
        # derivative length is unknown until GET; omit Content-Length here.
        if request.method == "HEAD":
            response = HttpResponse(content_type="image/jpeg")
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        try:
            with product_image_cache_lock(cache_path.with_name(f".{cache_key}.lock")):
                if not cache_path.is_file():
                    source = request_product_image(product_archive_id, variant="original", slot=slot)
                    derivatives = product_image_derivatives(source["body"])
                    for name, data in derivatives.items():
                        _store_image_cache(cache_path.with_name(f"{cache_key}-{name}.jpg"), data)
                body_bytes = cache_path.read_bytes()
            response = HttpResponse(body_bytes, content_type="image/jpeg")
            response["Content-Length"] = str(len(body_bytes))
            response["Cache-Control"] = "private, max-age=86400"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        except (ProductSourceError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            logger.warning("Unable to generate clear product image %s: %s", product_archive_id, exc)
            # Originals can be absent for older products. Return an existing
            # archive preview without saving it as the successful HD cache.
            try:
                source = request_product_image(product_archive_id, variant="preview", slot=slot)
            except ProductSourceError as fallback_exc:
                raise ApiError("商品图片暂时不可用", 502, "PRODUCT_IMAGE_UNAVAILABLE") from fallback_exc
            response = HttpResponse(source["body"], content_type=source["content_type"])
            response["Content-Length"] = str(len(source["body"]))
            response["Cache-Control"] = "private, max-age=60"
            response["X-Content-Type-Options"] = "nosniff"
            return response
    try:
        source = request_product_image(
            product_archive_id, method=request.method, variant=variant, slot=slot,
        )
    except ProductSourceError as exc:
        logger.warning("Unable to proxy product image %s: %s", product_archive_id, exc)
        raise ApiError("商品图片暂时不可用", 502, "PRODUCT_IMAGE_UNAVAILABLE") from exc
    body_bytes = source["body"]
    content_type = source["content_type"]
    if request.method == "GET":
        try:
            if width:
                with Image.open(BytesIO(body_bytes)) as image:
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((width, width), Image.Resampling.LANCZOS)
                    if image.mode not in {"RGB", "RGBA"}:
                        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    body_bytes = _bounded_webp_bytes(image, width)
                content_type = "image/webp"
                _store_image_cache(cache_path, body_bytes)
            elif content_type.split(";", 1)[0].strip().lower() == "image/jpeg":
                _store_image_cache(cache_path, body_bytes)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            logger.warning("Unable to cache product image %s: %s", product_archive_id, exc)
    response = HttpResponse(body_bytes, content_type=content_type)
    response["Content-Length"] = str(len(body_bytes)) if request.method == "GET" else source["content_length"] or "0"
    response["Cache-Control"] = "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view
def product_archive_detail(request, product_archive_id):
    current_user(request)
    method(request, "GET")
    product = Product.objects.filter(
        product_archive_id=product_archive_id,
        is_deleted=False,
    ).only("id", "product_archive_id", "archive_updated_at", "updated_at").first()
    if product is None:
        raise ApiError("商品不存在", 404, "NOT_FOUND")
    version = product.archive_updated_at or product.updated_at
    try:
        detail = request_product_detail(
            product_archive_id,
            cache_version=version.isoformat() if version else "",
            force_refresh=request.GET.get("refresh", "").lower() in {"1", "true", "yes"},
        )
    except ProductSourceError as exc:
        logger.warning("Unable to read product archive detail %s: %s", product_archive_id, exc)
        raise ApiError("商品详情暂时不可用", 502, "PRODUCT_DETAIL_UNAVAILABLE") from exc
    response = ok(detail)
    response["Cache-Control"] = "private, no-store"
    return response


@api_view
def product_archive_video(request, product_archive_id):
    current_user(request)
    method(request, "GET", "HEAD")
    if not Product.objects.filter(product_archive_id=product_archive_id, is_deleted=False).exists():
        raise ApiError("商品不存在", 404, "NOT_FOUND")
    try:
        video = request_product_video(
            product_archive_id, method=request.method, range_header=request.headers.get("Range", ""),
        )
    except ProductSourceError as exc:
        logger.warning("Unable to proxy product video %s: %s", product_archive_id, exc)
        raise ApiError("产品介绍视频暂时不可用", 502, "PRODUCT_VIDEO_UNAVAILABLE") from exc

    upstream = video["response"]
    if request.method == "HEAD" or video["status"] in {404, 416}:
        upstream.close()
        response = HttpResponse(status=video["status"], content_type=video["content_type"] or "video/mp4")
    else:
        def stream():
            try:
                while chunk := upstream.read(64 * 1024):
                    yield chunk
            finally:
                upstream.close()

        response = StreamingHttpResponse(stream(), status=video["status"], content_type=video["content_type"])
    if video["content_length"]:
        response["Content-Length"] = video["content_length"]
    if video["content_range"]:
        response["Content-Range"] = video["content_range"]
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view
def product_archive_asset(request, product_archive_id):
    current_user(request)
    method(request, "GET", "HEAD")
    if not Product.objects.filter(
        product_archive_id=product_archive_id,
        is_deleted=False,
    ).exists():
        raise ApiError("商品不存在", 404, "NOT_FOUND")
    relative_path = str(request.GET.get("path") or "").strip()
    if not relative_path:
        raise ApiError("产品资料路径无效", 400, "INVALID_ASSET_PATH")
    try:
        source = request_product_asset(product_archive_id, relative_path, method=request.method)
    except ProductSourceError as exc:
        logger.warning("Unable to proxy product asset %s (%s): %s", product_archive_id, relative_path, exc)
        raise ApiError("产品资料暂时不可用", 502, "PRODUCT_ASSET_UNAVAILABLE") from exc
    upstream = source["response"]
    if request.method == "HEAD":
        upstream.close()
        response = HttpResponse(content_type=source["content_type"])
    else:
        def stream():
            total = 0
            try:
                while chunk := upstream.read(64 * 1024):
                    total += len(chunk)
                    if total > PRODUCT_ASSET_MAX_BYTES:
                        logger.warning(
                            "Product asset %s (%s) exceeded the streaming size limit",
                            product_archive_id,
                            relative_path,
                        )
                        return
                    yield chunk
            finally:
                upstream.close()

        response = StreamingHttpResponse(stream(), content_type=source["content_type"])
    if source["content_length"]:
        response["Content-Length"] = source["content_length"]
    if source["content_disposition"]:
        response["Content-Disposition"] = source["content_disposition"]
    response["Cache-Control"] = source["cache_control"]
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


def _cart_summary(query, price_preference, price_preference_configured):
    items = [cart_item_out(item, price_preference, price_preference_configured) for item in query.select_related(
        "product", "product__category", "product__category__parent", "product__category__parent__parent", "product__category__parent__parent__parent",
    ).prefetch_related("product__media")]
    return {
        "items": items,
        "total_count": sum(item["quantity"] for item in items),
        "selected_count": sum(item["quantity"] for item in items if item["selected"]),
        "selected_amount": sum(
            item.get("display_subtotal") if item.get("display_subtotal") is not None else item["subtotal"]
            for item in items if item["selected"]
        ),
    }


def _cart_customization_identity(snapshot):
    if not isinstance(snapshot, dict):
        return ""
    value = {}
    for key in ("quote_customization", "customization", "option_selection"):
        candidate = snapshot.get(key)
        if candidate:
            value[key] = candidate
    if not value:
        return ""
    try:
        return hashlib.sha256(json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        return str(value)


@api_view
def cart_items(request, item_id=None, selection=False):
    user = require_permission(request, "mall.menu")
    price_preference, price_preference_configured = user_price_preference(user)
    query = CartItem.objects.filter(user=user).order_by("-updated_at")
    if request.method == "GET":
        return ok(_cart_summary(query, price_preference, price_preference_configured))
    payload = body(request)
    if request.method == "POST":
        product = Product.objects.prefetch_related("media", "attributes").get(pk=payload.get("product_id"), is_deleted=False)
        if product.status != "active":
            raise ApiError("商品已下架，请重新选择商品", 409, "PRODUCT_UNAVAILABLE")
        quantity = quantity_or_default(payload.get("quantity"))
        sku_attrs = json_value(payload.get("sku_attrs"), [])
        snapshot_override = json_value(payload.get("snapshot_json"), {})
        if not isinstance(snapshot_override, dict):
            raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
        snapshot_override.pop("cost_price", None)
        customization_identity = _cart_customization_identity(snapshot_override)
        item = next(
            (
                candidate for candidate in query.filter(product=product, sku_attrs=sku_attrs)
                if _cart_customization_identity(candidate.snapshot_json) == customization_identity
            ),
            None,
        )
        validate_lectern_lengths(
            [{"id": item.pk if item else None, "product_id": product.pk, "snapshot_json": snapshot_override}],
            [{"id": item.pk, "product_id": item.product_id, "snapshot_json": item.snapshot_json}] if item else [],
        )
        if item:
            item.quantity += quantity
            item.snapshot_json = {**(item.snapshot_json or {}), **snapshot_override}
        else:
            snapshot = {**product_out(product, True, show_sensitive=False), **snapshot_override}
            item = CartItem(user=user, product=product, quantity=quantity, unit_price=decimal_or_none(payload.get("unit_price")) if payload.get("unit_price") not in (None, "") else product.guide_price, sku_attrs=sku_attrs, snapshot_json=snapshot)
        item.save()
        return ok(cart_item_out(item, price_preference, price_preference_configured), "已加入收藏夹", 201)
    if request.method == "PUT" and selection:
        query.update(selected=bool(payload.get("selected")))
        return ok(_cart_summary(query, price_preference, price_preference_configured), "收藏夹已更新")
    if request.method == "PUT" and item_id:
        item = query.get(pk=item_id)
        if "quantity" in payload:
            item.quantity = quantity_or_default(payload["quantity"])
        if "selected" in payload:
            item.selected = bool(payload["selected"])
        if "unit_price" in payload:
            price = decimal_or_none(payload.get("unit_price"))
            if price is not None:
                item.unit_price = price
        if "snapshot_json" in payload:
            snapshot = json_value(payload.get("snapshot_json"), {})
            if not isinstance(snapshot, dict):
                raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
            snapshot.pop("cost_price", None)
            merged_snapshot = {**(item.snapshot_json or {}), **snapshot}
            validate_lectern_lengths(
                [{"id": item.pk, "product_id": item.product_id, "snapshot_json": merged_snapshot}],
                [{"id": item.pk, "product_id": item.product_id, "snapshot_json": item.snapshot_json}],
            )
            item.snapshot_json = merged_snapshot
        item.save()
        return ok(cart_item_out(item, price_preference, price_preference_configured), "收藏夹已更新")
    if request.method == "DELETE":
        if item_id:
            query.filter(pk=item_id).delete()
        else:
            query.delete()
        return ok(None, "已从收藏夹移除")
    raise ApiError("请求方法不受支持", 405)


ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
ALLOWED_FILE_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}


def _replace_media_urls(value, replacements):
    if isinstance(value, dict):
        return {key: _replace_media_urls(item, replacements) for key, item in value.items()}
    if isinstance(value, list):
        return [_replace_media_urls(item, replacements) for item in value]
    if isinstance(value, str):
        return replacements.get(value, value)
    return value


def _move_product_temp_images(product, raw_urls):
    media_root = Path(settings.MEDIA_ROOT).resolve()
    temp_root = (media_root / "products" / "temp").resolve()
    destination_root = (media_root / "products" / str(product.id)).resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    media_prefix = str(settings.MEDIA_URL)
    replacements = {}
    moved = []

    for original_url in raw_urls:
        clean_url = str(original_url or "").strip()
        if not clean_url or clean_url in replacements:
            continue
        path_url = clean_url.split("?", 1)[0]
        if not path_url.startswith(media_prefix):
            raise ApiError("临时图片地址无效", 422, "INVALID_TEMP_IMAGE_URL")
        source = (media_root / path_url[len(media_prefix):].lstrip("/\\")).resolve()
        if not source.is_relative_to(temp_root):
            raise ApiError("只能迁移临时商品图片", 422, "INVALID_TEMP_IMAGE_URL")
        destination = (destination_root / source.name).resolve()
        if not destination.is_relative_to(destination_root):
            raise ApiError("临时图片地址无效", 422, "INVALID_TEMP_IMAGE_URL")
        if source.is_file():
            if destination.exists() and destination != source:
                destination = destination_root / f"{uuid.uuid4().hex}{source.suffix.lower()}"
            source.replace(destination)
        elif not destination.is_file():
            raise ApiError("临时图片不存在，请重新上传", 422, "TEMP_IMAGE_NOT_FOUND")
        new_url = f"{media_prefix.rstrip('/')}/products/{product.id}/{destination.name}"
        replacements[clean_url] = new_url
        moved.append({"old_url": clean_url, "new_url": new_url})

    with transaction.atomic():
        locked_product = Product.objects.select_for_update().get(pk=product.pk, is_deleted=False)
        for old_url, new_url in replacements.items():
            locked_product.media.filter(url=old_url).update(url=new_url)
        updated_config = _replace_media_urls(locked_product.customization_config, replacements)
        if updated_config != locked_product.customization_config:
            locked_product.customization_config = updated_config
            locked_product.save(update_fields=["customization_config", "updated_at"])
    return {"moved": moved, "new_urls": [replacements.get(url, url) for url in raw_urls]}


@api_view
def upload(request, kind=None):
    if request.method == "POST" and kind in {"product-image", "product-file"}:
        actor = require_permission(request, "temp_product.edit" if kind == "product-image" else "solution.edit")
        uploaded = request.FILES.get("file") or request.FILES.get("image")
        if not uploaded:
            raise ApiError("请选择文件", 422)
        allowed = ALLOWED_IMAGE_TYPES if kind == "product-image" else {**ALLOWED_IMAGE_TYPES, **ALLOWED_FILE_TYPES}
        content_type = str(uploaded.content_type or "").lower()
        if content_type not in allowed:
            raise ApiError("不支持的文件类型", 422, "UNSUPPORTED_FILE_TYPE")
        limit = 10 * 1024 * 1024 if kind == "product-image" else 30 * 1024 * 1024
        if uploaded.size > limit:
            raise ApiError("文件大小超过限制", 422, "FILE_TOO_LARGE")
        product_id = int_or_none(request.POST.get("product_id"))
        if product_id:
            raise ApiError("正式商品图片由产品模块同步", 405, "PRODUCT_READ_ONLY")
        folder = "products/temp" if kind == "product-image" else "solutions/customization"
        relative = Path(folder) / f"{uuid.uuid4().hex}{allowed[content_type]}"
        destination = Path(settings.MEDIA_ROOT) / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as output:
            for chunk in uploaded.chunks():
                output.write(chunk)
        return ok({"url": f"{settings.MEDIA_URL}{relative.as_posix()}", "filename": uploaded.name, "size": uploaded.size})
    if request.method == "POST" and kind == "move-temp-images":
        raise ApiError("正式商品图片由产品模块同步", 405, "PRODUCT_READ_ONLY")
    if request.method == "DELETE" and kind in {"product-image", "product-file"}:
        actor = require_permission(request, "temp_product.edit" if kind == "product-image" else "solution.edit")
        payload = body(request) if request.content_type == "application/json" else request.POST
        url = str(payload.get("url") or "")
        prefix = settings.MEDIA_URL
        if url.startswith(prefix):
            candidate = (Path(settings.MEDIA_ROOT) / url[len(prefix):]).resolve()
            root = Path(settings.MEDIA_ROOT).resolve()
            allowed_root = (root / ("products/temp" if kind == "product-image" else "solutions/customization")).resolve()
            if not candidate.is_relative_to(allowed_root):
                raise ApiError("文件不属于当前业务目录", 405, "FILE_READ_ONLY")
            if candidate.is_relative_to(root) and candidate.is_file():
                candidate.unlink()
        return ok(None, "文件已删除")
    raise ApiError("请求方法不受支持", 405)
