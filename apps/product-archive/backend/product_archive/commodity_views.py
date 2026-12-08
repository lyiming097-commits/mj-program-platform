from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.views.decorators.csrf import csrf_exempt

from .commodity_service import (
    CommodityValidationError,
    REPRESENTATIVE_GALLERY_KEYS,
    REPRESENTATIVE_PRODUCT_UNSET,
    commodity_revision,
    commodity_attribute_options,
    commodity_to_dict,
    normalize_commodity_payload,
    positive_int,
    save_commodity_representative_product,
    save_commodity_attribute,
    save_product_attributes,
    save_commodity_product_bindings,
)
from .models import (
    ProductArchiveCommodity,
    ProductArchiveCommodityField,
    ProductArchiveCommodityProduct,
    ProductArchiveProduct,
    ProductArchiveProductCommodityValue,
)


COMMODITY_PERMISSION_KEY = "commodityInfo"


class ProductAttributePermissionError(CommodityValidationError):
    """Raised when a commodity editor tries to change a protected field."""


def _views():
    # Import lazily to avoid a module cycle: the product serializers in views
    # also use commodity_service.
    from . import views

    return views


def _commodity_edit_allowed(request):
    """Return whether this request may edit the commodity workflow.

    Product attributes are maintained from the commodity editor as part of
    binding products.  That workflow must not disappear merely because the
    same field is hidden or read-only in the standalone product detail page.
    The product-domain scope is still checked separately before any write.
    """
    views = _views()
    if views.request_is_product_archive_admin(request):
        return True
    return views.field_permission_is_editable(
        views.effective_product_field_permissions(request),
        COMMODITY_PERMISSION_KEY,
    )


def _json_error(message, status=400):
    return _views().json_response({"ok": False, "error": message, "message": message}, status=status)


def _clear_commodity_prefetch_state(commodity):
    for attribute in (
        "_commodity_fields_prefetched",
        "_active_product_bindings_prefetched",
    ):
        if hasattr(commodity, attribute):
            delattr(commodity, attribute)


def _visible_permission(request, *, edit=False):
    views = _views()
    if views.request_is_product_archive_admin(request):
        return None
    permissions = views.effective_product_field_permissions(request)
    allowed = (
        views.field_permission_is_editable(permissions, COMMODITY_PERMISSION_KEY)
        if edit
        else views.field_permission_is_visible(permissions, COMMODITY_PERMISSION_KEY)
    )
    if allowed:
        return None
    label = "管理" if edit else "查看"
    return _json_error(f"当前无商品{label}权限", 403)


def _allowed_products(request, queryset=None):
    views = _views()
    queryset = queryset if queryset is not None else ProductArchiveProduct.objects.all()
    return views.filter_product_queryset_by_managed_domains(queryset, request).filter(
        deleted_at__isnull=True,
    )


def _scope_product_ids(request, product_ids):
    ids = {int(value) for value in product_ids}
    if not ids:
        return set()
    return set(_allowed_products(request, ProductArchiveProduct.objects.filter(pk__in=ids)).values_list("pk", flat=True))


def _restrict_payload_to_scope(request, payload):
    allowed_ids = _scope_product_ids(request, payload.get("productIds") or [])
    if len(allowed_ids) != len(set(payload.get("productIds") or [])):
        return None, "商品下属产品包含当前账号无权管理的产品"
    payload["productIds"] = [product_id for product_id in payload.get("productIds") or [] if product_id in allowed_ids]
    values = payload.get("productValues")
    if isinstance(values, dict):
        if any(int(product_id) not in allowed_ids for product_id in values):
            return None, "商品属性值包含当前账号无权管理的产品"
    product_attributes = payload.get("productAttributes")
    if isinstance(product_attributes, dict):
        if any(int(product_id) not in allowed_ids for product_id in product_attributes):
            return None, "产品属性包含当前账号无权管理的产品"
    representative_product_id = payload.get(
        "representativeProductId",
        REPRESENTATIVE_PRODUCT_UNSET,
    )
    if (
        representative_product_id not in {REPRESENTATIVE_PRODUCT_UNSET, None}
        and representative_product_id not in allowed_ids
    ):
        return None, "代表产品必须属于当前账号可管理的下属产品"
    return payload, None


def _merge_scope_product_ids(request, commodity, requested_ids):
    views = _views()
    managed_names = views.effective_product_managed_domain_names(request)
    if managed_names is None:
        return requested_ids, set()
    current_ids = list(
        commodity.product_bindings.filter(
            is_active=True,
            product__deleted_at__isnull=True,
        ).values_list("product_id", flat=True)
    )
    allowed_current = set(_scope_product_ids(request, current_ids))
    requested_ids = list(requested_ids)
    allowed_requested = _scope_product_ids(request, requested_ids)
    if set(requested_ids) != allowed_requested:
        raise CommodityValidationError("商品下属产品包含当前账号无权管理的产品")
    preserved_ids = {
        product_id for product_id in current_ids if product_id not in allowed_current
    }
    return [
        *[product_id for product_id in current_ids if product_id in preserved_ids],
        *[product_id for product_id in requested_ids if product_id not in current_ids or product_id in allowed_current],
    ], preserved_ids


def _restrict_commodity_payload(request, payload):
    if _views().request_has_unrestricted_product_access(request):
        return payload
    visible_ids = _scope_product_ids(request, payload.get("productIds") or [])
    visible_products = []
    for row in payload.get("products") or []:
        if not isinstance(row, dict) or int(row.get("id") or 0) not in visible_ids:
            continue
        row = dict(row)
        if not _commodity_edit_allowed(request) and not _product_attribute_visible(request, row):
            row.pop("productAttribute", None)
        visible_products.append(row)
    payload["products"] = visible_products
    payload["productIds"] = [product_id for product_id in payload.get("productIds") or [] if product_id in visible_ids]
    payload["productCount"] = len(payload["productIds"])
    representative_product_id = payload.get("representativeProductId")
    representative = payload.get("representativeProduct")
    if representative_product_id not in visible_ids:
        payload["representativeProductId"] = None
        payload["representativeProduct"] = None
        payload["representativeProductRestricted"] = bool(representative_product_id)
        for key in REPRESENTATIVE_GALLERY_KEYS:
            payload.pop(key, None)
        return payload

    payload["representativeProductRestricted"] = False
    if isinstance(representative, dict):
        representative = dict(representative)
        if not _commodity_edit_allowed(request) and not _product_attribute_visible(request, representative):
            representative.pop("productAttribute", None)
        image_permissions = _views().effective_product_field_permissions(
            request,
            str(representative.get("productDomain") or "").strip(),
        )
        if not _views().field_permission_is_visible(image_permissions, "imageData"):
            for key in REPRESENTATIVE_GALLERY_KEYS:
                representative.pop(key, None)
                payload.pop(key, None)
        payload["representativeProduct"] = representative
    return payload


def _product_attribute_permission(request, product_or_row):
    views = _views()
    if _commodity_edit_allowed(request):
        return "edit"
    if isinstance(product_or_row, dict):
        product_domain = str(product_or_row.get("productDomain") or "").strip()
    else:
        product_domain = str(getattr(product_or_row, "product_domain", "") or "").strip()
    cache = getattr(request, "_commodity_product_attribute_permissions", None)
    if cache is None:
        cache = {}
        setattr(request, "_commodity_product_attribute_permissions", cache)
    if product_domain not in cache:
        permissions = views.effective_product_field_permissions(request, product_domain)
        cache[product_domain] = views.normalize_product_field_permission(
            permissions.get("productAttribute"),
            "productAttribute",
        )
    return cache[product_domain]


def _product_attribute_visible(request, product_or_row):
    return _product_attribute_permission(request, product_or_row) != "hidden"


def _validate_product_attribute_changes(
    request,
    product_attributes,
    target_product_ids,
    *,
    preserved_product_ids=None,
):
    """Validate per-product attribute edits and drop unchanged hidden rows."""
    if not product_attributes:
        return {}
    target_ids = {int(product_id) for product_id in (target_product_ids or [])}
    attribute_ids = {int(product_id) for product_id in product_attributes}
    if not attribute_ids.issubset(target_ids):
        raise CommodityValidationError("产品属性包含未绑定的产品")
    if not _views().request_is_product_archive_admin(request):
        allowed_ids = _scope_product_ids(request, attribute_ids)
        if allowed_ids != attribute_ids:
            raise ProductAttributePermissionError("产品属性包含当前账号无权管理的产品")
    products = list(
        ProductArchiveProduct.objects.select_for_update().filter(
            pk__in=attribute_ids,
            deleted_at__isnull=True,
        )
    )
    products_by_id = {product.pk: product for product in products}
    if len(products_by_id) != len(attribute_ids):
        raise CommodityValidationError("产品不存在或已在回收站")
    preserved_ids = {int(product_id) for product_id in (preserved_product_ids or set())}
    sanitized = dict(product_attributes)
    for product_id, product in products_by_id.items():
        requested = product_attributes[str(product_id)]
        current = str(getattr(product, "product_attribute", "") or "").strip()
        if not current:
            current = "普通产品"
        if requested != current and (
                product_id in preserved_ids
            or (
                not _commodity_edit_allowed(request)
                and not _views().field_permission_is_editable(
                    _views().effective_product_field_permissions(request, product.product_domain),
                    "productAttribute",
                )
            )
        ):
            raise ProductAttributePermissionError("当前账号没有产品属性编辑权限")
        if product_id in preserved_ids:
            # A scoped editor may receive a complete payload containing an
            # unchanged out-of-scope row. It must not be treated as an edit.
            sanitized.pop(str(product_id), None)
    return sanitized


def _commodity_queryset(request):
    field_queryset = ProductArchiveCommodityField.objects.order_by(
        "sort_order",
        "id",
    ).prefetch_related("options")
    binding_queryset = ProductArchiveCommodityProduct.objects.filter(
        is_active=True,
        product__deleted_at__isnull=True,
    ).select_related("product").order_by("sort_order", "id").prefetch_related(Prefetch(
        "product__commodity_values",
        queryset=ProductArchiveProductCommodityValue.objects.select_related("field", "option"),
        to_attr="_commodity_values_prefetched",
    ))
    queryset = ProductArchiveCommodity.objects.select_related(
        "representative_product",
    ).filter(
        deleted_at__isnull=True,
    ).prefetch_related(
        Prefetch("fields", queryset=field_queryset, to_attr="_commodity_fields_prefetched"),
        Prefetch(
            "product_bindings",
            queryset=binding_queryset,
            to_attr="_active_product_bindings_prefetched",
        ),
    )
    if _views().request_has_unrestricted_product_access(request):
        return queryset
    from .domains.commodity_storage import visible_legacy_commodity_ids
    from .domains.context import current_domain
    if current_domain() is None:
        owners = _views().effective_product_managed_domain_names(request)
        visible_ids = visible_legacy_commodity_ids(owners)
        if visible_ids is not None:
            queryset = queryset.filter(pk__in=visible_ids)
    visible_product_ids = _allowed_products(request).values("pk")
    active_products = ProductArchiveCommodityProduct.objects.filter(
        commodity_id=OuterRef("pk"),
        is_active=True,
        product__deleted_at__isnull=True,
    )
    visible_products = active_products.filter(product_id__in=visible_product_ids)
    return queryset.annotate(
        _has_active_products=Exists(active_products),
        _has_visible_products=Exists(visible_products),
    ).filter(Q(_has_active_products=False) | Q(_has_visible_products=True))


def _find_commodity(request, pk, *, lock=False):
    queryset = _commodity_queryset(request).filter(pk=pk)
    if lock:
        # representative_product is nullable and therefore joined with LEFT
        # OUTER JOIN. PostgreSQL cannot lock the nullable side of that join,
        # so limit the row lock to the commodity table itself.
        queryset = queryset.select_for_update(of=("self",))
    return queryset.first()


@csrf_exempt
def commodities(request):
    views = _views()
    if request.method == "GET":
        denied = _visible_permission(request)
        if denied is not None:
            return denied
        queryset = _commodity_queryset(request)
        keyword = str(request.GET.get("keyword") or request.GET.get("q") or "").strip()
        if keyword:
            queryset = queryset.filter(Q(name__icontains=keyword) | Q(short_name__icontains=keyword))
        rows = []
        for commodity in queryset.order_by("short_name", "name", "id"):
            payload = commodity_to_dict(commodity, include_products=True)
            payload = _restrict_commodity_payload(request, payload)
            rows.append(payload)
        return views.json_response({
            "ok": True,
            "items": rows,
            "total": len(rows),
            "canManage": _commodity_edit_allowed(request),
            "commodityAttributeOptionsByDomain": {
                "合作设备": commodity_attribute_options("合作设备"),
                "default": commodity_attribute_options(""),
            },
        })

    if request.method != "POST":
        return views.method_not_allowed()
    denied = _visible_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = views.parse_body(request)
    if payload is None:
        return _json_error("请求数据格式错误")
    try:
        normalized = normalize_commodity_payload(payload)
        normalized, scope_error = _restrict_payload_to_scope(request, normalized)
        if scope_error:
            return _json_error(scope_error, 403)
        with transaction.atomic():
            duplicate = ProductArchiveCommodity.objects.filter(
                deleted_at__isnull=True,
                short_name__iexact=normalized["shortName"],
                name__iexact=normalized["name"],
            ).exists()
            if duplicate:
                return _json_error("商品简称和商品名称组合已存在", 409)
            if "productAttributes" in normalized:
                normalized["productAttributes"] = _validate_product_attribute_changes(
                    request,
                    normalized["productAttributes"],
                    normalized.get("productIds", []),
                )
            product_ids = normalized.get("productIds", [])
            if not product_ids:
                return _json_error("商品至少需要一个下属产品")
            commodity = ProductArchiveCommodity.objects.create(
                name=normalized["name"],
                short_name=normalized["shortName"],
                status=normalized["status"],
                commodity_attribute=normalized["commodityAttribute"],
                representative_product_id=normalized.get("representativeProductId") or product_ids[0],
            )
            if normalized.get("fields") is not None:
                from .commodity_service import _save_fields

                _save_fields(commodity, normalized["fields"])
            save_commodity_product_bindings(
                commodity,
                product_ids,
                normalized.get("productValues"),
                normalized.get("productAttributes"),
                normalized.get("representativeProductId", REPRESENTATIVE_PRODUCT_UNSET),
            )
            commodity.refresh_from_db()
            save_commodity_attribute(commodity, normalized["commodityAttribute"] if ("commodityAttribute" in payload or "commodity_attribute" in payload) else None)
    except ProductAttributePermissionError as exc:
        return _json_error(str(exc), 403)
    except (CommodityValidationError, ValueError) as exc:
        return _json_error(str(exc))
    except IntegrityError:
        return _json_error("商品或属性名称已存在，请刷新后重试", 409)
    return views.json_response({
        "ok": True,
        "item": _restrict_commodity_payload(request, commodity_to_dict(commodity)),
    }, status=201)


@csrf_exempt
def commodity_detail(request, pk):
    views = _views()
    try:
        commodity_id = positive_int(pk, "商品编号")
    except CommodityValidationError as exc:
        return _json_error(str(exc), 404)

    if request.method == "GET":
        denied = _visible_permission(request)
        if denied is not None:
            return denied
        commodity = _find_commodity(request, commodity_id)
        if commodity is None:
            return _json_error("商品不存在或当前无权查看", 404)
        return views.json_response({
            "ok": True,
            "item": _restrict_commodity_payload(request, commodity_to_dict(commodity)),
        })

    if request.method not in {"PUT", "PATCH", "DELETE"}:
        return views.method_not_allowed()
    denied = _visible_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = views.parse_body(request)
    if payload is None:
        return _json_error("请求数据格式错误")

    with transaction.atomic():
        commodity = _find_commodity(request, commodity_id, lock=True)
        if commodity is None:
            return _json_error("商品不存在或当前无权编辑", 404)
        expected_revision = str(payload.get("revision") or "").strip()
        if not expected_revision:
            return _json_error("缺少商品修订号，请刷新后重试", 409)
        if expected_revision != commodity_revision(commodity):
            return _json_error("商品已被其他用户更新，请刷新后重试", 409)
        if request.method == "DELETE":
            current_ids = list(commodity.product_bindings.filter(is_active=True).values_list("product_id", flat=True))
            if (
                not views.request_is_product_archive_admin(request)
                and set(current_ids) - _scope_product_ids(request, current_ids)
            ):
                return _json_error("该商品包含当前账号无权管理的产品，不能删除", 403)
            commodity.deleted_at = views.timezone.now()
            commodity.status = "废弃"
            commodity.representative_product = None
            commodity.save(update_fields=[
                "deleted_at",
                "status",
                "representative_product",
                "updated_at",
            ])
            commodity.product_bindings.filter(is_active=True).update(is_active=False, updated_at=views.timezone.now())
            return views.json_response({"ok": True, "item": {"id": commodity.pk, "deleted": True}})

        try:
            source = dict(payload)
            current_products = []
            if request.method == "PATCH":
                source.setdefault("name", commodity.name)
                source.setdefault("shortName", source.get("short_name", commodity.short_name))
                source.setdefault("status", commodity.status)
                if {"productIds", "productValues", "fields"}.intersection(source):
                    current = _restrict_commodity_payload(request, commodity_to_dict(commodity))
                    current_products = current["products"]
                    source.setdefault("productIds", current["productIds"])
            normalized = normalize_commodity_payload(source)
            if current_products:
                kept_ids = set(normalized["productIds"])
                existing_values = {
                    str(product["id"]): product["commodityValues"]
                    for product in current_products if product["id"] in kept_ids
                }
                normalized["productValues"] = views.merge_patch_payload(
                    existing_values, normalized.get("productValues", {}),
                )
            preserved_value_product_ids = set()
            if "productIds" in normalized:
                normalized["productIds"], preserved_value_product_ids = _merge_scope_product_ids(
                    request,
                    commodity,
                    normalized["productIds"],
                )
                visible_ids = _scope_product_ids(request, normalized["productIds"])
                if len(visible_ids) < len(set(normalized["productIds"])) and not views.request_is_product_archive_admin(request):
                    # The merge above intentionally retains out-of-scope rows.
                    normalized["productIds"] = list(normalized["productIds"])
            if "productAttributes" in normalized:
                target_product_ids = normalized.get("productIds")
                if target_product_ids is None:
                    target_product_ids = commodity.product_bindings.filter(
                        is_active=True,
                        product__deleted_at__isnull=True,
                    ).values_list("product_id", flat=True)
                normalized["productAttributes"] = _validate_product_attribute_changes(
                    request,
                    normalized["productAttributes"],
                    target_product_ids,
                    preserved_product_ids=preserved_value_product_ids,
                )
            duplicate = ProductArchiveCommodity.objects.filter(
                deleted_at__isnull=True,
                short_name__iexact=normalized["shortName"],
                name__iexact=normalized["name"],
            ).exclude(pk=commodity.pk).exists()
            if duplicate:
                return _json_error("商品简称和商品名称组合已存在", 409)
            if normalized.get("fields") is not None:
                from .commodity_service import _save_fields

                _save_fields(commodity, normalized["fields"])
            commodity.name = normalized["name"]
            commodity.short_name = normalized["shortName"]
            commodity.status = normalized["status"]
            commodity.save(update_fields=[
                "name",
                "short_name",
                "status",
                "updated_at",
            ])
            if "productIds" in normalized:
                save_commodity_product_bindings(
                    commodity,
                    normalized["productIds"],
                    normalized.get("productValues"),
                    normalized.get("productAttributes"),
                    normalized.get("representativeProductId", REPRESENTATIVE_PRODUCT_UNSET),
                    preserve_value_product_ids=preserved_value_product_ids,
                )
            else:
                if "representativeProductId" in normalized:
                    save_commodity_representative_product(
                        commodity,
                        representative_product_id=normalized["representativeProductId"],
                    )
                if "productAttributes" in normalized:
                    save_product_attributes(
                        normalized["productAttributes"],
                        product_ids=target_product_ids,
                        preserve_product_ids=preserved_value_product_ids,
                    )
            commodity.refresh_from_db()
            _clear_commodity_prefetch_state(commodity)
            save_commodity_attribute(commodity, normalized["commodityAttribute"] if ("commodityAttribute" in payload or "commodity_attribute" in payload) else None)
        except ProductAttributePermissionError as exc:
            transaction.set_rollback(True)
            return _json_error(str(exc), 403)
        except (CommodityValidationError, ValueError) as exc:
            # This handler is inside the atomic block. Explicitly mark the
            # transaction for rollback so a failed save cannot leave earlier
            # option deletions or field updates committed.
            transaction.set_rollback(True)
            return _json_error(str(exc))
        except IntegrityError:
            transaction.set_rollback(True)
            return _json_error("商品或属性名称已存在，请刷新后重试", 409)

    return views.json_response({
        "ok": True,
        "item": _restrict_commodity_payload(request, commodity_to_dict(commodity)),
    })
