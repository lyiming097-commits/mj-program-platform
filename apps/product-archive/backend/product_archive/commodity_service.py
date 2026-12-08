"""Business helpers for the product archive's commodity hierarchy.

Commodity data deliberately lives outside ProductArchiveProduct.payload. The
product payload is already used by the global product-field system; keeping
commodity fields in relational tables gives renamed fields and options stable
identities and lets the database enforce one active commodity per product.
"""

from __future__ import annotations

from collections import defaultdict

from django.utils import timezone

from .models import (
    ProductArchiveCommodity,
    ProductArchiveCommodityField,
    ProductArchiveCommodityOption,
    ProductArchiveCommodityProduct,
    ProductArchiveProduct,
    ProductArchiveProductCommodityValue,
)


COMMODITY_FIELD_TYPE_SINGLE_SELECT = ProductArchiveCommodityField.FIELD_TYPE_SINGLE_SELECT
COMMODITY_ATTRIBUTE_VALUES = {
    value for value, _label in ProductArchiveCommodity.ATTRIBUTE_CHOICES
}
COMMODITY_ATTRIBUTE_COLOR_SCHEMES = {
    ProductArchiveCommodity.ATTRIBUTE_ECONOMY: {
        "text": "#0F766E",
        "background": "#CCFBF1",
    },
    ProductArchiveCommodity.ATTRIBUTE_NORMAL: {
        "text": "#475569",
        "background": "#F1F5F9",
    },
    ProductArchiveCommodity.ATTRIBUTE_RECOMMENDED: {
        "text": "#2563EB",
        "background": "#DBEAFE",
    },
    ProductArchiveCommodity.ATTRIBUTE_COST_EFFECTIVE: {
        "text": "#15803D",
        "background": "#DCFCE7",
    },
    ProductArchiveCommodity.ATTRIBUTE_STAR: {
        "text": "#DC2626",
        "background": "#FEE2E2",
    },
}
COMMODITY_ATTRIBUTE_COLOR_SCHEMES.update({
    ProductArchiveCommodity.ATTRIBUTE_PRIMARY: {"text": "#DC2626", "background": "#FEE2E2"},
    ProductArchiveCommodity.ATTRIBUTE_SECONDARY: {"text": "#2563EB", "background": "#DBEAFE"},
    ProductArchiveCommodity.ATTRIBUTE_ALTERNATIVE: {"text": "#0F766E", "background": "#CCFBF1"},
    ProductArchiveCommodity.ATTRIBUTE_PENDING: {"text": "#475569", "background": "#F1F5F9"},
})
PRODUCT_ATTRIBUTE_VALUES = {
    value for value, _label in ProductArchiveProduct.PRODUCT_ATTRIBUTE_CHOICES
}
COMMODITY_MAX_PRODUCTS = 1000
COMMODITY_MAX_FIELDS = 100
COMMODITY_MAX_OPTIONS = 100
# A missing representative value means "keep the current representative" on
# update.  An explicit null is accepted from clients, but is normalized to the
# first remaining product whenever the commodity still has products.
REPRESENTATIVE_PRODUCT_UNSET = object()
REPRESENTATIVE_GALLERY_KEYS = (
    "imageThumb",
    "imagePreview",
    "detailImageThumbs",
    "detailImagePreviews",
    "otherImageThumbs",
    "otherImagePreviews",
)


class CommodityValidationError(ValueError):
    """Raised when a commodity payload cannot be safely persisted."""


def commodity_attribute_options(product_domain):
    choices = (ProductArchiveCommodity.PARTNER_ATTRIBUTE_CHOICES
               if product_domain == "合作设备"
               else ProductArchiveCommodity.STANDARD_ATTRIBUTE_CHOICES)
    return [value for value, _label in choices]


def commodity_attribute_payload(commodity, representative):
    domain = representative.product_domain if representative is not None else ""
    options = commodity_attribute_options(domain)
    default = (ProductArchiveCommodity.ATTRIBUTE_PENDING if domain == "合作设备"
               else ProductArchiveCommodity.ATTRIBUTE_NORMAL)
    # Legacy normal partner goods have no recommendation yet. A domain change
    # must never translate a recommendation into a different recommendation.
    attribute = commodity.commodity_attribute if commodity.commodity_attribute in options else default
    return {
        "commodityAttribute": attribute,
        "commodityAttributeOptions": options,
        "commodityAttributeDefault": default,
        **commodity_attribute_color_payload(attribute),
    }


def commodity_attribute_payload_map(commodities):
    commodities = {commodity.pk: commodity for commodity in commodities}
    bindings = defaultdict(list)
    for binding in ProductArchiveCommodityProduct.objects.select_related("product").filter(
        commodity_id__in=commodities, is_active=True, product__deleted_at__isnull=True,
    ).order_by("sort_order", "id"):
        bindings[binding.commodity_id].append(binding)
    return {
        pk: commodity_attribute_payload(commodity, representative_product_for_commodity(commodity, bindings[pk]))
        for pk, commodity in commodities.items()
    }


def save_commodity_attribute(commodity, requested=None):
    """Validate against the final, unscoped bindings inside the write transaction."""
    contract = commodity_attribute_payload(commodity, representative_product_for_commodity(commodity))
    value = contract["commodityAttribute"] if requested is None else requested
    if value not in contract["commodityAttributeOptions"]:
        raise CommodityValidationError("当前商品分类的商品属性只能选择：" + "、".join(contract["commodityAttributeOptions"]))
    if commodity.commodity_attribute != value:
        commodity.commodity_attribute = value
        commodity.save(update_fields=["commodity_attribute", "updated_at"])


def commodity_attribute_color(value) -> str:
    return commodity_attribute_color_scheme(value)["text"]


def commodity_attribute_color_scheme(value) -> dict[str, str]:
    scheme = COMMODITY_ATTRIBUTE_COLOR_SCHEMES.get(str(value or "").strip())
    if scheme is None:
        return {"text": "", "background": ""}
    return dict(scheme)


def commodity_attribute_color_payload(value) -> dict[str, str]:
    scheme = commodity_attribute_color_scheme(value)
    return {
        # Retained for consumers deployed before the explicit two-color contract.
        "commodityAttributeColor": scheme["text"],
        "commodityAttributeTextColor": scheme["text"],
        "commodityAttributeBackgroundColor": scheme["background"],
    }


def clean_text(value) -> str:
    return str(value or "").strip()


def bounded_text(value, label: str, max_length: int, *, required: bool = False) -> str:
    result = clean_text(value)
    if required and not result:
        raise CommodityValidationError(f"{label}必填")
    if len(result) > max_length:
        raise CommodityValidationError(f"{label}不能超过{max_length}个字符")
    return result


def positive_int(value, label: str) -> int:
    if isinstance(value, bool):
        raise CommodityValidationError(f"{label}无效")
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError):
        raise CommodityValidationError(f"{label}无效") from None
    if not 0 < result <= 9223372036854775807:
        raise CommodityValidationError(f"{label}无效")
    return result


def sort_order(value, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise CommodityValidationError("排序值无效") from None
    if result < 0 or result > 2_147_483_647:
        raise CommodityValidationError("排序值无效")
    return result


def commodity_revision(commodity) -> str:
    return commodity.updated_at.isoformat() if commodity and commodity.updated_at else ""


def _option_lookup(field):
    options = list(field.options.all())
    by_id = {str(option.pk): option for option in options}
    by_key = {option.key: option for option in options}
    return options, by_id, by_key


def product_summary(product):
    return {
        "id": product.pk,
        "kingdeeCode": product.kingdee_code or "",
        "name": product.name,
        "shortName": product.short_name,
        "model": product.model,
        "productDomain": product.product_domain,
        "levelTwo": product.level_two,
        "category": product.category,
        "levelFour": product.level_four,
        "productAttribute": getattr(
            product,
            "product_attribute",
            ProductArchiveProduct.PRODUCT_ATTRIBUTE_NORMAL,
        ) or ProductArchiveProduct.PRODUCT_ATTRIBUTE_NORMAL,
        "deleted": product.deleted_at is not None,
    }


def _empty_representative_gallery():
    return {
        "imageThumb": "",
        "imagePreview": "",
        "detailImageThumbs": [],
        "detailImagePreviews": [],
        "otherImageThumbs": [],
        "otherImagePreviews": [],
    }


def representative_product_for_commodity(commodity, bindings=None):
    """Return the selected active product, falling back to binding order.

    The fallback keeps old or manually repaired rows usable even if the
    representative foreign key points at a recycled product.  Save paths still
    enforce the stronger invariant that the selected product is an active
    binding of this commodity.
    """
    if commodity is None:
        return None
    if bindings is None:
        prefetched = getattr(commodity, "_active_product_bindings_prefetched", None)
        if prefetched is not None:
            bindings = sorted(prefetched, key=lambda item: (item.sort_order, item.pk))
        else:
            bindings = list(
                commodity.product_bindings.select_related("product")
                .filter(is_active=True, product__deleted_at__isnull=True)
                .order_by("sort_order", "id")
            )
    else:
        bindings = sorted(bindings, key=lambda item: (item.sort_order, item.pk))

    candidate_id = getattr(commodity, "representative_product_id", None)
    if candidate_id:
        try:
            candidate = commodity.representative_product
        except ProductArchiveProduct.DoesNotExist:
            candidate = None
        active_product_ids = {binding.product_id for binding in bindings}
        if (
            candidate is not None
            and candidate.deleted_at is None
            and candidate.pk in active_product_ids
        ):
            return candidate

    for binding in bindings:
        product = getattr(binding, "product", None)
        if product is not None and product.deleted_at is None:
            return product
    return None


def representative_product_gallery(product):
    if product is None:
        return _empty_representative_gallery()
    # Import lazily: views imports commodity_service for product projections.
    from .views import product_gallery_variant_payload

    gallery = product_gallery_variant_payload(product)
    empty_gallery = _empty_representative_gallery()
    return {
        key: gallery.get(key, empty_gallery[key])
        for key in REPRESENTATIVE_GALLERY_KEYS
    }


def representative_product_to_dict(product, *, include_images=True):
    if product is None:
        return None
    result = product_summary(product)
    if include_images:
        result.update(representative_product_gallery(product))
    return result


def active_commodity_binding(product_or_id, *, lock: bool = False):
    product_id = getattr(product_or_id, "pk", product_or_id)
    queryset = ProductArchiveCommodityProduct.objects.select_related("commodity", "product").filter(
        product_id=product_id,
        is_active=True,
        commodity__deleted_at__isnull=True,
    )
    if lock:
        queryset = queryset.select_for_update()
    return queryset.first()


def _fields_for_commodity(commodity, *, include_disabled: bool = True):
    prefetched = getattr(commodity, "_commodity_fields_prefetched", None)
    if prefetched is not None:
        fields = sorted(prefetched, key=lambda field: (field.sort_order, field.pk))
        return fields if include_disabled else [field for field in fields if field.enabled]
    queryset = commodity.fields.all().prefetch_related("options").order_by("sort_order", "id")
    if not include_disabled:
        queryset = queryset.filter(enabled=True)
    return list(queryset)


def _values_for_product(commodity, product):
    rows = ProductArchiveProductCommodityValue.objects.select_related("field", "option").filter(
        product=product,
        field__commodity=commodity,
    )
    return {row.field_id: row for row in rows}


def field_to_dict(field, values_by_field=None):
    values_by_field = values_by_field or {}
    current = values_by_field.get(field.pk)
    options = list(field.options.all())
    return {
        "id": field.pk,
        "key": field.key,
        "name": field.name,
        "label": field.name,
        "fieldType": field.field_type,
        "required": bool(field.required),
        "enabled": bool(field.enabled),
        "sortOrder": field.sort_order,
        "options": [
            {
                "id": option.pk,
                "key": option.key,
                "label": option.label,
                "value": option.label,
                "enabled": bool(option.enabled),
                "sortOrder": option.sort_order,
            }
            for option in options
        ],
        "valueOptionId": current.option_id if current else None,
        "valueOptionKey": current.option.key if current else "",
        "value": current.option.label if current else "",
    }


def empty_product_commodity_payload():
    return {
        "commodity": None,
        "commodityId": None,
        "commodityProductId": None,
        "commodityFields": [],
        "commodityValues": {},
    }


def commodity_binding_payload(binding, fields, values, attribute_payload=None):
    commodity = binding.commodity
    if attribute_payload is None:
        attribute_payload = commodity_attribute_payload(commodity, representative_product_for_commodity(commodity))
    return {
        "commodity": {
            "id": commodity.pk,
            "key": commodity.key,
            "name": commodity.name,
            "shortName": commodity.short_name,
            "status": commodity.status,
            **attribute_payload,
            "representativeProductId": commodity.representative_product_id,
        },
        "commodityId": commodity.pk,
        "commodityProductId": binding.pk,
        "commodityFields": [field_to_dict(field, values) for field in fields],
        "commodityValues": {
            field.key: values[field.pk].option.key
            for field in fields
            if field.pk in values
        },
    }


def product_commodity_payload(product, *, include_disabled_fields: bool = True):
    binding = active_commodity_binding(product)
    if binding is None:
        return empty_product_commodity_payload()
    commodity = binding.commodity
    fields = _fields_for_commodity(commodity, include_disabled=include_disabled_fields)
    values = _values_for_product(commodity, product)
    return commodity_binding_payload(binding, fields, values)


def product_commodity_payload_map(products, *, include_disabled_fields: bool = True):
    product_list = list(products or [])
    product_ids = [product.pk for product in product_list]
    if not product_ids:
        return {}

    result = {
        product_id: empty_product_commodity_payload()
        for product_id in product_ids
    }
    bindings_by_product = {}
    bindings = ProductArchiveCommodityProduct.objects.select_related("commodity", "commodity__representative_product").filter(
        product_id__in=product_ids,
        is_active=True,
        commodity__deleted_at__isnull=True,
    ).order_by("product_id", "id")
    for binding in bindings:
        bindings_by_product.setdefault(binding.product_id, binding)
    if not bindings_by_product:
        return result

    commodity_ids = {binding.commodity_id for binding in bindings_by_product.values()}
    field_queryset = ProductArchiveCommodityField.objects.filter(
        commodity_id__in=commodity_ids,
    ).prefetch_related("options").order_by("commodity_id", "sort_order", "id")
    if not include_disabled_fields:
        field_queryset = field_queryset.filter(enabled=True)
    fields_by_commodity = defaultdict(list)
    for field in field_queryset:
        fields_by_commodity[field.commodity_id].append(field)

    values_by_product = defaultdict(dict)
    value_rows = ProductArchiveProductCommodityValue.objects.select_related(
        "field", "option",
    ).filter(
        product_id__in=bindings_by_product,
        field__commodity_id__in=commodity_ids,
    )
    for row in value_rows:
        binding = bindings_by_product.get(row.product_id)
        if binding is not None and row.field.commodity_id == binding.commodity_id:
            values_by_product[row.product_id][row.field_id] = row

    attribute_payloads = commodity_attribute_payload_map(binding.commodity for binding in bindings_by_product.values())
    for product_id, binding in bindings_by_product.items():
        result[product_id] = commodity_binding_payload(
            binding,
            fields_by_commodity.get(binding.commodity_id, []),
            values_by_product.get(product_id, {}),
            attribute_payloads[binding.commodity_id],
        )
    return result


def commodity_summary_map(products):
    product_list = list(products or [])
    if not product_list:
        return {}
    bindings = list(ProductArchiveCommodityProduct.objects.select_related(
        "commodity",
        "commodity__representative_product",
        "product",
    ).filter(
        product_id__in=[product.pk for product in product_list],
        is_active=True,
        commodity__deleted_at__isnull=True,
    ).order_by("product_id", "id"))
    fallback_products = {}
    for binding in bindings:
        fallback_products.setdefault(binding.commodity_id, binding.product)

    result = {}
    attribute_payloads = commodity_attribute_payload_map(binding.commodity for binding in bindings)
    representative_payloads = {}
    for binding in bindings:
        commodity = binding.commodity
        if commodity.pk not in representative_payloads:
            representative_product = commodity.representative_product
            if representative_product is None or representative_product.deleted_at is not None:
                representative_product = fallback_products.get(commodity.pk)
            gallery = representative_product_gallery(representative_product)
            representative = representative_product_to_dict(
                representative_product,
                include_images=False,
            )
            if representative is not None:
                representative.update(gallery)
            representative_payloads[commodity.pk] = {
                "representativeProductId": (
                    representative_product.pk if representative_product is not None else None
                ),
                "representativeProduct": representative,
                **gallery,
            }
        representative_product_id = representative_payloads[commodity.pk]["representativeProductId"]
        is_representative = binding.product_id == representative_product_id
        result.setdefault(binding.product_id, {
            "id": binding.commodity_id,
            "key": commodity.key,
            "name": commodity.name,
            "shortName": commodity.short_name,
            "status": commodity.status,
            **attribute_payloads[commodity.pk],
            # Existing commodity consumers choose the first member as the card
            # and detail representative. Keep database binding order intact but
            # project the selected representative first for those consumers.
            "sortOrder": 0 if is_representative else binding.sort_order + 1,
            "bindingSortOrder": binding.sort_order,
            "isRepresentative": is_representative,
            "productCount": None,
            **representative_payloads[commodity.pk],
        })
    if not result:
        return result
    commodity_ids = {item["id"] for item in result.values()}
    fields_by_commodity = defaultdict(list)
    for field in ProductArchiveCommodityField.objects.filter(
        commodity_id__in=commodity_ids,
    ).order_by("commodity_id", "sort_order", "id"):
        fields_by_commodity[field.commodity_id].append(field)
    value_rows = ProductArchiveProductCommodityValue.objects.select_related(
        "field", "option",
    ).filter(
        product_id__in=list(result),
        field__commodity_id__in=commodity_ids,
    )
    for row in value_rows:
        summary = result.get(row.product_id)
        if summary is None or row.field.commodity_id != summary["id"]:
            continue
        summary.setdefault("commodityValues", {})[row.field.key] = row.option.key
        summary.setdefault("commodityValueLabels", {})[row.field.key] = row.option.label
    for summary in result.values():
        value_keys = summary.get("commodityValues", {})
        value_labels = summary.get("commodityValueLabels", {})
        summary["fields"] = [
            {
                "key": field.key,
                "name": field.name,
                "enabled": bool(field.enabled),
                "sortOrder": field.sort_order,
                "valueOptionKey": value_keys.get(field.key, ""),
                "value": value_labels.get(field.key, ""),
            }
            for field in fields_by_commodity.get(summary["id"], [])
            if field.enabled or field.key in value_keys
        ]
    return result


def commodity_to_dict(commodity, *, include_products: bool = True):
    fields = _fields_for_commodity(commodity, include_disabled=True)
    prefetched_bindings = getattr(commodity, "_active_product_bindings_prefetched", None)
    bindings = (
        sorted(prefetched_bindings, key=lambda binding: (binding.sort_order, binding.pk))
        if prefetched_bindings is not None
        else list(
            commodity.product_bindings.select_related("product")
            .filter(is_active=True, product__deleted_at__isnull=True)
            .order_by("sort_order", "id")
        )
    )
    product_ids = [binding.product_id for binding in bindings]
    representative_product = representative_product_for_commodity(commodity, bindings)
    representative_gallery = representative_product_gallery(representative_product)
    representative = representative_product_to_dict(
        representative_product,
        include_images=False,
    )
    if representative is not None:
        representative.update(representative_gallery)
    values_by_product = defaultdict(dict)
    if product_ids:
        if all(hasattr(binding.product, "_commodity_values_prefetched") for binding in bindings):
            value_rows = [
                row
                for binding in bindings
                for row in binding.product._commodity_values_prefetched
                if row.field.commodity_id == commodity.pk
            ]
        else:
            value_rows = ProductArchiveProductCommodityValue.objects.select_related("field", "option").filter(
                product_id__in=product_ids,
                field__commodity=commodity,
            )
        for row in value_rows:
            values_by_product[row.product_id][row.field_id] = row
    result = {
        "id": commodity.pk,
        "key": commodity.key,
        "name": commodity.name,
        "shortName": commodity.short_name,
        "status": commodity.status,
        **commodity_attribute_payload(commodity, representative_product),
        "representativeProductId": (
            representative_product.pk if representative_product is not None else None
        ),
        "representativeProduct": representative,
        # 商品分类始终跟随代表产品，不在商品表中保存第二份分类数据。
        "productDomain": representative.get("productDomain", "") if representative else "",
        "levelTwo": representative.get("levelTwo", "") if representative else "",
        "category": representative.get("category", "") if representative else "",
        "levelFour": representative.get("levelFour", "") if representative else "",
        **representative_gallery,
        "revision": commodity_revision(commodity),
        "fields": [field_to_dict(field) for field in fields],
        "productIds": product_ids,
        "products": [],
        "updatedAt": commodity.updated_at.isoformat() if commodity.updated_at else "",
    }
    if include_products:
        for binding in bindings:
            row = product_summary(binding.product)
            row["bindingId"] = binding.pk
            row["sortOrder"] = binding.sort_order
            row["commodityValues"] = {
                field.key: values_by_product[binding.product_id][field.pk].option.key
                for field in fields
                if field.pk in values_by_product[binding.product_id]
            }
            row["commodityValueLabels"] = {
                field.key: values_by_product[binding.product_id][field.pk].option.label
                for field in fields
                if field.pk in values_by_product[binding.product_id]
            }
            result["products"].append(row)
    return result


def normalize_value_map(raw_values):
    if raw_values in (None, ""):
        return {}
    if not isinstance(raw_values, dict):
        raise CommodityValidationError("商品属性值必须是对象")
    if len(raw_values) > COMMODITY_MAX_FIELDS:
        raise CommodityValidationError("商品属性值数量过多")
    return {clean_text(key): clean_text(value) for key, value in raw_values.items() if clean_text(key)}


def normalize_product_attribute_value(value):
    normalized = bounded_text(value, "产品属性", 16, required=True)
    if normalized not in PRODUCT_ATTRIBUTE_VALUES:
        raise CommodityValidationError("产品属性无效")
    return normalized


def normalize_product_attribute_map(raw_attributes):
    if raw_attributes in (None, ""):
        return {}
    if not isinstance(raw_attributes, dict):
        raise CommodityValidationError("产品属性必须按产品编号组织")
    if len(raw_attributes) > COMMODITY_MAX_PRODUCTS:
        raise CommodityValidationError("产品属性数量过多")
    result = {}
    for raw_product_id, raw_value in raw_attributes.items():
        product_id = positive_int(raw_product_id, "产品编号")
        result[str(product_id)] = normalize_product_attribute_value(raw_value)
    return result


def _field_specs(raw_fields):
    if raw_fields is None:
        return None
    if not isinstance(raw_fields, list):
        raise CommodityValidationError("商品属性字段必须是数组")
    if len(raw_fields) > COMMODITY_MAX_FIELDS:
        raise CommodityValidationError("商品属性字段不能超过100个")
    result = []
    seen_keys = set()
    seen_names = set()
    for index, raw in enumerate(raw_fields):
        if not isinstance(raw, dict):
            raise CommodityValidationError("商品属性字段中的每一项都必须是对象")
        field_id = raw.get("id")
        field_key = bounded_text(raw.get("key"), "商品属性字段标识", 96) if raw.get("key") not in (None, "") else ""
        name = bounded_text(raw.get("name") or raw.get("label"), "商品属性字段名称", 128, required=True)
        name_key = name.casefold()
        if name_key in seen_names:
            raise CommodityValidationError("商品属性字段名称不能重复")
        seen_names.add(name_key)
        if field_key and field_key in seen_keys:
            raise CommodityValidationError("商品属性字段标识不能重复")
        if field_key:
            seen_keys.add(field_key)
        field_type = clean_text(raw.get("fieldType") or raw.get("type")) or COMMODITY_FIELD_TYPE_SINGLE_SELECT
        if field_type != COMMODITY_FIELD_TYPE_SINGLE_SELECT:
            raise CommodityValidationError("当前只支持单选商品属性字段")
        raw_options = raw.get("options", [])
        if not isinstance(raw_options, list) or len(raw_options) > COMMODITY_MAX_OPTIONS:
            raise CommodityValidationError(f"“{name}”的选项数量无效")
        options = []
        seen_option_labels = set()
        for option_index, raw_option in enumerate(raw_options):
            if isinstance(raw_option, dict):
                option_id = raw_option.get("id")
                option_key = bounded_text(raw_option.get("key"), "商品属性选项标识", 96) if raw_option.get("key") not in (None, "") else ""
                label = raw_option.get("label") or raw_option.get("value")
                enabled = raw_option.get("enabled") is not False
            else:
                option_id = None
                option_key = ""
                label = raw_option
                enabled = True
            label = bounded_text(label, "商品属性选项", 128, required=True)
            label_key = label.casefold()
            if label_key in seen_option_labels:
                raise CommodityValidationError(f"“{name}”的选项不能重复")
            seen_option_labels.add(label_key)
            options.append({
                "id": option_id,
                "key": option_key,
                "label": label,
                "enabled": enabled,
                "sortOrder": sort_order(raw_option.get("sortOrder") if isinstance(raw_option, dict) else None, option_index),
            })
        enabled = raw.get("enabled") is not False
        if enabled and not any(option["enabled"] for option in options):
            raise CommodityValidationError(f"“{name}”至少需要一个可用选项")
        result.append({
            "id": field_id,
            "key": field_key,
            "name": name,
            "fieldType": field_type,
            "required": True,
            "enabled": enabled,
            "sortOrder": sort_order(raw.get("sortOrder"), index),
            "options": options,
        })
    return result


def normalize_commodity_payload(payload):
    if not isinstance(payload, dict):
        raise CommodityValidationError("请求数据格式错误")
    result = {
        "name": bounded_text(payload.get("name"), "商品名称", 255, required=True),
        "shortName": bounded_text(payload.get("shortName") or payload.get("short_name"), "商品简称", 128, required=True),
        "status": bounded_text(payload.get("status") or "启用", "商品状态", 16),
        "commodityAttribute": bounded_text(
            payload.get("commodityAttribute")
            or payload.get("commodity_attribute")
            or ProductArchiveCommodity.ATTRIBUTE_NORMAL,
            "商品属性",
            16,
        ),
    }
    if result["status"] not in {"启用", "废弃"}:
        raise CommodityValidationError("商品状态无效")
    if result["commodityAttribute"] not in COMMODITY_ATTRIBUTE_VALUES:
        raise CommodityValidationError("商品属性无效")
    fields = _field_specs(payload.get("fields")) if "fields" in payload else None
    if fields is not None:
        result["fields"] = fields
    if "productIds" in payload:
        raw_product_ids = payload.get("productIds")
        if not isinstance(raw_product_ids, list) or len(raw_product_ids) > COMMODITY_MAX_PRODUCTS:
            raise CommodityValidationError("下属产品数量无效")
        product_ids = []
        seen = set()
        for raw_id in raw_product_ids:
            product_id = positive_int(raw_id, "产品编号")
            if product_id in seen:
                continue
            seen.add(product_id)
            product_ids.append(product_id)
        result["productIds"] = product_ids
    representative_key = (
        "representativeProductId"
        if "representativeProductId" in payload
        else "representative_product_id"
        if "representative_product_id" in payload
        else None
    )
    if representative_key is not None:
        raw_representative_product_id = payload.get(representative_key)
        result["representativeProductId"] = (
            None
            if raw_representative_product_id in (None, "")
            else positive_int(raw_representative_product_id, "代表产品编号")
        )
    if "productAttributes" in payload or "product_attributes" in payload:
        raw_attributes = (
            payload.get("productAttributes")
            if "productAttributes" in payload
            else payload.get("product_attributes")
        )
        result["productAttributes"] = normalize_product_attribute_map(raw_attributes)
        if "productIds" in result:
            product_id_set = set(result["productIds"])
            if any(int(product_id) not in product_id_set for product_id in result["productAttributes"]):
                raise CommodityValidationError("产品属性包含未绑定的产品")
    if "productValues" in payload:
        if not isinstance(payload.get("productValues"), dict):
            raise CommodityValidationError("商品属性值必须按产品编号组织")
        result["productValues"] = {
            str(positive_int(product_id, "产品编号")): normalize_value_map(values)
            for product_id, values in payload["productValues"].items()
        }
        if "productIds" in result:
            product_id_set = set(result["productIds"])
            if any(int(product_id) not in product_id_set for product_id in result["productValues"]):
                raise CommodityValidationError("商品属性值包含未绑定的产品")
    return result


def _resolve_field_specs(commodity, specs):
    existing_fields = {
        str(field.pk): field
        for field in commodity.fields.select_for_update().prefetch_related("options").all()
    }
    existing_fields.update({field.key: field for field in existing_fields.values()})
    resolved = []
    for spec in specs:
        field = None
        if spec["id"] not in (None, ""):
            field = existing_fields.get(str(spec["id"]))
            if field is None:
                foreign_field = ProductArchiveCommodityField.objects.filter(pk=spec["id"]).first()
                if foreign_field is not None:
                    raise CommodityValidationError("商品属性字段归属不正确")
                raise CommodityValidationError("商品属性字段不存在，请刷新后重试")
            if spec["key"] and spec["key"] != field.key:
                raise CommodityValidationError("商品属性字段标识不匹配，请刷新后重试")
        elif spec["key"]:
            field = existing_fields.get(spec["key"])
        if field is not None and field.commodity_id != commodity.pk:
            raise CommodityValidationError("商品属性字段归属不正确")
        resolved.append((field, spec))
    return resolved


def _save_field_options(field, specs):
    existing_options = list(field.options.select_for_update().all())
    existing = {str(option.pk): option for option in existing_options}
    existing.update({option.key: option for option in existing_options})
    retained = []
    retained_option_ids = set()
    for option_spec in specs:
        option = None
        if option_spec["id"] not in (None, ""):
            option = existing.get(str(option_spec["id"]))
            if option is None:
                foreign_option = ProductArchiveCommodityOption.objects.filter(pk=option_spec["id"]).first()
                if foreign_option is not None:
                    raise CommodityValidationError("商品属性选项归属不正确")
                raise CommodityValidationError("商品属性选项不存在，请刷新后重试")
            if option_spec["key"] and option_spec["key"] != option.key:
                raise CommodityValidationError("商品属性选项标识不匹配，请刷新后重试")
        elif option_spec["key"]:
            option = existing.get(option_spec["key"])
        if option is not None and option.field_id != field.pk:
            raise CommodityValidationError("商品属性选项归属不正确")
        # Commodity options are labels, not historical records. A removed
        # option must disappear instead of becoming a grey, disabled chip.
        if not option_spec["enabled"]:
            continue
        retained.append((option, option_spec))
        if option is not None:
            retained_option_ids.add(option.pk)

    removed_option_ids = [
        option.pk
        for option in existing_options
        if option.pk not in retained_option_ids
    ]
    if removed_option_ids:
        affected_product_ids = list(
            ProductArchiveProductCommodityValue.objects.filter(
                option_id__in=removed_option_ids,
            ).values_list("product_id", flat=True)
        )
        # The FK intentionally protects values from accidental ad-hoc deletes;
        # this explicit product-option removal is the one business path that
        # is allowed to clean those values first.
        ProductArchiveProductCommodityValue.objects.filter(
            option_id__in=removed_option_ids,
        ).delete()
        ProductArchiveCommodityOption.objects.filter(pk__in=removed_option_ids).delete()
        if affected_product_ids:
            ProductArchiveProduct.objects.filter(pk__in=affected_product_ids).update(
                updated_at=timezone.now(),
            )

    for option, option_spec in retained:
        if option is None:
            option = ProductArchiveCommodityOption(field=field)
            if option_spec["key"]:
                option.key = option_spec["key"]
        option.label = option_spec["label"]
        option.enabled = True
        option.sort_order = option_spec["sortOrder"]
        option.save()


def _save_fields(commodity, specs):
    resolved = _resolve_field_specs(commodity, specs)
    seen_ids = set()
    saved_fields = []
    for field, spec in resolved:
        if field is None:
            field = ProductArchiveCommodityField(commodity=commodity)
            if spec["key"]:
                field.key = spec["key"]
        field.name = spec["name"]
        field.field_type = spec["fieldType"]
        field.required = True
        field.enabled = spec["enabled"]
        field.sort_order = spec["sortOrder"]
        field.save()
        _save_field_options(field, spec["options"])
        saved_fields.append(field)
        seen_ids.add(field.pk)
    commodity.fields.exclude(pk__in=seen_ids).update(enabled=False)
    return saved_fields


def save_product_commodity_values(product, commodity, raw_values, *, enforce_required=True):
    value_map = normalize_value_map(raw_values)
    fields = _fields_for_commodity(commodity, include_disabled=True)
    values_by_key = {field.key: field for field in fields}
    values_by_id = {str(field.pk): field for field in fields}
    normalized = {}
    for raw_key, raw_option in value_map.items():
        field = values_by_key.get(raw_key) or values_by_id.get(raw_key)
        if field is None:
            raise CommodityValidationError("商品属性字段不存在，请刷新后重试")
        if not raw_option:
            continue
        _, options_by_id, options_by_key = _option_lookup(field)
        option = options_by_id.get(raw_option) or options_by_key.get(raw_option)
        if option is None:
            raise CommodityValidationError(f"“{field.name}”的选项不存在，请刷新后重试")
        current = ProductArchiveProductCommodityValue.objects.filter(product=product, field=field).select_related("option").first()
        if not option.enabled and (current is None or current.option_id != option.pk):
            raise CommodityValidationError(f"“{field.name}”的选项已停用")
        normalized[field.key] = option

    for field in fields:
        if not field.enabled:
            continue
        option = normalized.get(field.key)
        if enforce_required and option is None:
            raise CommodityValidationError(f"商品“{product.short_name or product.name}”的“{field.name}”必填")
        if option is None:
            ProductArchiveProductCommodityValue.objects.filter(product=product, field=field).delete()
            continue
        ProductArchiveProductCommodityValue.objects.update_or_create(
            product=product,
            field=field,
            defaults={"option": option},
        )
    ProductArchiveProductCommodityValue.objects.filter(product=product).exclude(field__commodity=commodity).delete()
    product.save(update_fields=["updated_at"])
    return {key: option.key for key, option in normalized.items()}


def save_product_attribute(product, value):
    normalized = normalize_product_attribute_value(value)
    payload = dict(product.payload) if isinstance(product.payload, dict) else {}
    payload_changed = payload.get("productAttribute") != normalized
    field_changed = product.product_attribute != normalized
    if not field_changed and not payload_changed:
        return False
    product.product_attribute = normalized
    payload["productAttribute"] = normalized
    product.payload = payload
    product.save(update_fields=["product_attribute", "payload", "updated_at"])
    return True


def save_product_attributes(product_attributes, *, product_ids=None, preserve_product_ids=None):
    attributes = normalize_product_attribute_map(product_attributes)
    if not attributes:
        return []
    attribute_ids = {int(product_id) for product_id in attributes}
    if product_ids is not None:
        allowed_ids = {int(product_id) for product_id in product_ids}
        if not attribute_ids.issubset(allowed_ids):
            raise CommodityValidationError("产品属性包含未绑定的产品")
    preserved_ids = {int(product_id) for product_id in (preserve_product_ids or set())}
    if attribute_ids.intersection(preserved_ids):
        raise CommodityValidationError("当前账号无权调整该商品下属产品")
    products = list(
        ProductArchiveProduct.objects.select_for_update().filter(
            pk__in=attribute_ids,
            deleted_at__isnull=True,
        )
    )
    products_by_id = {product.pk: product for product in products}
    missing = attribute_ids.difference(products_by_id)
    if missing:
        raise CommodityValidationError("产品不存在或已在回收站")
    changed = []
    for product_id, value in attributes.items():
        product = products_by_id[int(product_id)]
        if save_product_attribute(product, value):
            changed.append(product)
    return changed


def apply_product_commodity_values(product, payload, *, enforce_required=True):
    if "commodityValues" not in payload:
        return False
    binding = active_commodity_binding(product, lock=True)
    raw_values = payload.get("commodityValues")
    if binding is None:
        if normalize_value_map(raw_values):
            raise CommodityValidationError("产品尚未绑定商品，不能保存商品属性")
        return False
    save_product_commodity_values(
        product,
        binding.commodity,
        raw_values,
        enforce_required=enforce_required,
    )
    return True


def save_commodity_product_bindings(
    commodity,
    product_ids,
    product_values=None,
    product_attributes=None,
    representative_product_id=REPRESENTATIVE_PRODUCT_UNSET,
    *,
    preserve_value_product_ids=None,
):
    product_ids = list(product_ids or [])
    if not product_ids:
        raise CommodityValidationError("商品至少需要一个下属产品")
    preserve_value_product_ids = {int(value) for value in (preserve_value_product_ids or set())}
    products = list(ProductArchiveProduct.objects.select_for_update().filter(
        pk__in=product_ids,
        deleted_at__isnull=True,
    ))
    by_id = {product.pk: product for product in products}
    missing = [product_id for product_id in product_ids if product_id not in by_id]
    if missing:
        raise CommodityValidationError("下属产品中包含不存在或已在回收站的产品")
    other_bindings = ProductArchiveCommodityProduct.objects.select_for_update().select_related("commodity").filter(
        product_id__in=product_ids,
        is_active=True,
    ).exclude(commodity=commodity)
    if other_bindings.exists():
        other = other_bindings.first()
        name = other.commodity.short_name or other.commodity.name
        raise CommodityValidationError(f"产品已绑定商品“{name}”，一个产品只能绑定一个商品")

    current_bindings = {
        binding.product_id: binding
        for binding in ProductArchiveCommodityProduct.objects.select_for_update().select_related("product").filter(
            commodity=commodity,
        )
    }
    wanted = set(product_ids)
    for product_id, binding in current_bindings.items():
        # Product recycle-bin operations keep their relations intact so a
        # later restore does not silently lose commodity ownership.
        if binding.product.deleted_at is not None:
            continue
        if binding.is_active and product_id not in wanted:
            binding.is_active = False
            binding.save(update_fields=["is_active", "updated_at"])
            ProductArchiveProductCommodityValue.objects.filter(product_id=product_id, field__commodity=commodity).delete()
            product = ProductArchiveProduct.objects.filter(pk=product_id).first()
            if product:
                product.save(update_fields=["updated_at"])

    product_values = product_values if isinstance(product_values, dict) else {}
    product_attributes = normalize_product_attribute_map(product_attributes)
    attribute_ids = {int(product_id) for product_id in product_attributes}
    if not attribute_ids.issubset(wanted):
        raise CommodityValidationError("产品属性包含未绑定的产品")
    if attribute_ids.intersection(preserve_value_product_ids):
        raise CommodityValidationError("当前账号无权调整该商品下属产品")
    for index, product_id in enumerate(product_ids):
        product = by_id[product_id]
        binding = current_bindings.get(product_id)
        if product_id in preserve_value_product_ids:
            if binding is None or not binding.is_active:
                raise CommodityValidationError("当前账号无权调整该商品下属产品")
            continue
        if binding is None:
            binding = ProductArchiveCommodityProduct(commodity=commodity, product=product)
        binding.is_active = True
        binding.sort_order = index
        binding.save()
        if str(product_id) in product_attributes:
            save_product_attribute(product, product_attributes[str(product_id)])
        # Always validate the complete active field set for every bound
        # product. A missing productValues entry is an empty value map, not a
        # reason to bypass required-attribute validation.
        save_product_commodity_values(
            product,
            commodity,
            product_values.get(str(product_id), {}),
            enforce_required=True,
        )

    save_commodity_representative_product(
        commodity,
        product_ids=product_ids,
        representative_product_id=representative_product_id,
    )


def save_commodity_representative_product(
    commodity,
    *,
    product_ids=None,
    representative_product_id=REPRESENTATIVE_PRODUCT_UNSET,
):
    if product_ids is None:
        product_ids = list(
            commodity.product_bindings.filter(
                is_active=True,
                product__deleted_at__isnull=True,
            ).order_by("sort_order", "id").values_list("product_id", flat=True)
        )
    else:
        product_ids = [int(product_id) for product_id in product_ids]
    product_id_set = set(product_ids)

    if representative_product_id is REPRESENTATIVE_PRODUCT_UNSET:
        selected_id = commodity.representative_product_id
        if selected_id not in product_id_set:
            selected_id = product_ids[0] if product_ids else None
    elif representative_product_id is None:
        selected_id = product_ids[0] if product_ids else None
    else:
        selected_id = positive_int(representative_product_id, "代表产品编号")
        if selected_id not in product_id_set:
            stale_recycled_representative = (
                selected_id == commodity.representative_product_id
                and commodity.product_bindings.filter(
                    product_id=selected_id,
                    is_active=True,
                    product__deleted_at__isnull=False,
                ).exists()
            )
            if stale_recycled_representative:
                selected_id = product_ids[0] if product_ids else None
            else:
                raise CommodityValidationError("代表产品必须属于当前商品")

    if commodity.representative_product_id == selected_id:
        return selected_id
    commodity.representative_product_id = selected_id
    commodity.save(update_fields=["representative_product", "updated_at"])
    return selected_id


def replace_recycled_representative_product(product):
    """Move commodities off a product that has just entered the recycle bin."""
    product_id = getattr(product, "pk", product)
    commodities = ProductArchiveCommodity.objects.select_for_update().filter(
        representative_product_id=product_id,
        deleted_at__isnull=True,
    )
    for commodity in commodities:
        replacement_id = (
            commodity.product_bindings.filter(
                is_active=True,
                product__deleted_at__isnull=True,
            )
            .exclude(product_id=product_id)
            .order_by("sort_order", "id")
            .values_list("product_id", flat=True)
            .first()
        )
        commodity.representative_product_id = replacement_id
        commodity.save(update_fields=["representative_product", "updated_at"])


def validate_product_commodity_change(product, payload):
    if "commodityId" not in payload and "commodityProductId" not in payload:
        return
    binding = active_commodity_binding(product)
    supplied = payload.get("commodityId")
    if supplied in (None, ""):
        if binding is not None:
            raise CommodityValidationError("商品归属请在商品管理中调整")
        return
    supplied_id = positive_int(supplied, "商品编号")
    if binding is None or binding.commodity_id != supplied_id:
        raise CommodityValidationError("商品归属请在商品管理中调整")
