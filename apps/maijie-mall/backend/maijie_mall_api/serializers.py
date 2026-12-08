import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from decimal import Decimal

from .api_utils import model_dict, scalar
from .category_utils import clean_category_name
from .card_covers import card_cover_fields
from .image_quality import PRODUCT_IMAGE_CACHE_VERSION, PRODUCT_LIST_IMAGE_WIDTH
from .models import Permission, Product, Role
from .pricing import product_price_fields
from .temp_product_compat import effective_archive_parameters, image_urls
from .temp_product_fields import (
    normalize_optional_product_archive_ids,
    normalize_package_size,
)


def user_out(user):
    from .role_assignments import effective_role_codes

    roles = effective_role_codes(user)
    role_query = Role.objects.filter(code__in=roles, status="active")
    permissions = list(role_query.values_list("permissions__code", flat=True).distinct())
    if user.can_use_system_admin:
        roles = ["admin"]
    if "admin" in roles:
        permissions = ["*", *list(Permission.objects.values_list("code", flat=True))]
    field_permissions = [code for code in permissions if code.startswith("product.") and ".view" in code]
    return {
        "id": user.id,
        "user_id": user.auth_user_id,
        "username": user.auth_user_id,
        "name": user.name,
        "avatar_url": user.avatar_url,
        "status": user.status,
        "department_id": user.department_id,
        "department_name": user.department.name if user.department else None,
        "roles": roles,
        "role_ids": list(role_query.values_list("id", flat=True)),
        "permissions": permissions,
        "field_permissions": field_permissions,
        "can_use_system_admin": user.can_use_system_admin,
        "created_at": user.created_at.isoformat(),
    }


def category_out(
    category, nested=True, include_inactive=False, include_pending=False,
    product_counts=None, children_by_parent=None,
):
    result = {
        "id": category.id,
        "name": clean_category_name(category.name),
        "parent_id": category.parent_id,
        "sort_order": category.sort_order,
        "source_sort_order": category.source_sort_order,
        "display_order": float(category.display_order),
        "is_source": category.source_origin == "product_archive",
        "status": category.status,
        "icon": category.icon,
        "description": category.description,
        "introduction_video_url": category.introduction_video_url,
        "introduction_videos": category.introduction_videos,
        "introduction_files": category.introduction_files,
        "product_count": int((product_counts or {}).get(category.id, 0)),
    }
    if nested:
        if children_by_parent is not None:
            result["children"] = [
                category_out(
                    item,
                    include_inactive=include_inactive,
                    include_pending=include_pending,
                    product_counts=product_counts,
                    children_by_parent=children_by_parent,
                )
                for item in children_by_parent.get(category.id, [])
            ]
            return result
        # Legacy category trees were imported by an older mall version and
        # are not user-created mall taxonomy. Keep them out of every active
        # category tree, including the settings view that includes inactive
        # categories so current local categories can still be re-enabled.
        children = category.children.exclude(source_origin="legacy")
        if not include_pending:
            # A temporary product may create a leaf category before its
            # conversion request is approved. Keep that draft taxonomy out of
            # the mall and category settings until the review succeeds.
            children = children.exclude(source_origin="temp_pending")
        if not include_inactive:
            children = children.filter(status="active")
        else:
            # An inactive archive node without a mall-owned override is stale
            # taxonomy from an older archive snapshot, not a user-disabled
            # category. Keep only explicitly disabled nodes in settings.
            children = children.exclude(
                source_origin="product_archive",
                status="inactive",
                mall_status_override="",
            )
        result["children"] = [
            category_out(
                item,
                include_inactive=include_inactive,
                include_pending=include_pending,
                product_counts=product_counts,
            )
            for item in children.order_by("display_order", "id")
        ]
    return result


def catalog_out(catalog, nested=True, include_inactive=False):
    result = model_dict(catalog, [
        "id", "name", "code", "parent_id", "catalog_kind", "product_scope", "product_owner",
        "product_type", "route_path", "route_query", "sort_order", "status", "description",
    ])
    if nested:
        children = catalog.children.all()
        if not include_inactive:
            children = children.filter(status="active")
        result["children"] = [
            catalog_out(item, include_inactive=include_inactive)
            for item in children.order_by("sort_order", "id")
        ]
    return result


PRODUCT_SENSITIVE_FIELDS = {
    "cost_price": "product.cost.view",
    "supplier": "product.supplier.view",
    "purchase_cycle": "product.purchase.view",
    "internal_remark": "product.remark.view",
}

PRODUCT_SUMMARY_FIELDS = (
    "id", "product_archive_id", "name", "full_name", "kingdee_code", "category_id", "mall_catalog_id", "brand", "model", "lifecycle",
    "guide_price", "a1_price", "a0_price", "bom_price", "salesperson_price", "dealer_price", "budget_price", "market_reference_price",
    "status", "tags", "is_discount", "is_custom_product", "commodity_info", "has_installation_fee", "installation_fee",
    "has_debugging_fee", "debugging_fee", "archive_updated_at", "updated_at", "card_cover_slot",
)

OPPORTUNITY_SUMMARY_FIELDS = (
    "id", "source_opportunity_id", "name", "customer_name", "stage", "crm_status", "owner_id", "created_by_id", "order_type",
    "expected_amount", "solution_amount", "own_product_a1_total", "is_pinned", "presales_completed", "updated_at",
)


def _archive_image_revision(product):
    if not getattr(product, "product_archive_id", None):
        return ""
    version = getattr(product, "archive_updated_at", None)
    return version.isoformat() if version else ""


def _with_archive_image_revision(url, revision):
    value = str(url or "").strip()
    if not value.startswith("/api/maijie-mall/product-archive-products/"):
        return value
    parsed = urlsplit(value)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if revision:
        query["revision"] = revision
    query["image_quality"] = PRODUCT_IMAGE_CACHE_VERSION
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def listing_image_url(url, revision=""):
    """Use a bounded thumbnail for repeated list/category views."""
    value = str(url or "").strip()
    if value.startswith("/api/maijie-mall/product-archive-products/"):
        parsed = urlsplit(value)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        query["width"] = str(PRODUCT_LIST_IMAGE_WIDTH)
        query.pop("original", None)
        value = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
        return _with_archive_image_revision(value, revision)
    return value or None


def preview_image_url(url, revision=""):
    """Use the archive preview when opening a list or detail thumbnail."""
    value = str(url or "").strip()
    if value.startswith("/api/maijie-mall/product-archive-products/"):
        parsed = urlsplit(value)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        query.pop("width", None)
        query.pop("original", None)
        query["variant"] = "preview"
        value = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
        return _with_archive_image_revision(value, revision)
    return value or None


def product_media_out(media, revision=""):
    data = model_dict(media, ["id", "type", "url", "filename", "size", "sort_order"])
    if media.type == "image":
        raw_url = str(media.url or "").strip()
        data["url"] = listing_image_url(raw_url, revision)
        data["preview_url"] = preview_image_url(raw_url, revision)
    return data


def category_path(category):
    names = []
    while category is not None:
        names.append(clean_category_name(category.name))
        category = category.parent
    return list(reversed(names))


def category_order_path(category):
    """Return the current display order for every category level.

    Category names are not a reliable proxy for the product-archive order
    (for example, numeric or prefixed names sort differently), so list views
    carry this path alongside the human-readable category path.
    """
    nodes = []
    while category is not None:
        nodes.append(category)
        category = category.parent
    return [float(node.display_order) for node in reversed(nodes)]


def product_category_path(product):
    return category_path(product.category)


def refresh_category_snapshot(snapshot, category):
    path = category_path(category)
    snapshot["category_path"] = path
    snapshot["category_order_path"] = category_order_path(category)
    snapshot["primary_category_name"] = path[0] if path else ""


def product_summary_out(product, price_preference=None, price_preference_configured=False):
    media = getattr(product, "listing_media", None)
    if media is None:
        media = product.media.all()
    media = sorted(media, key=lambda item: (int(item.sort_order or 0), item.id))
    image_sources = [item.url for item in media if item.type == "image"]
    image_url = image_sources[0] if image_sources else None
    image_revision = _archive_image_revision(product)
    result = model_dict(product, PRODUCT_SUMMARY_FIELDS)
    cover = card_cover_fields(product, media)
    cover["card_cover_image_url"] = listing_image_url(cover["card_cover_image_url"], image_revision)
    result.update(cover)
    hidden_local_category = (
        (product.is_discount or product.is_custom_product)
        and clean_category_name(product.category.name) == "未分类"
    )
    category_path = [] if hidden_local_category else product_category_path(product)
    commodity = product.commodity_info if isinstance(product.commodity_info, dict) else {}
    product_attribute = str(commodity.get("productAttribute") or commodity.get("product_attribute") or "普通产品").strip()
    if product_attribute not in {"普通产品", "推荐产品", "流量产品", "明星产品"}:
        product_attribute = "普通产品"
    result.update({
        "category_name": "" if hidden_local_category else product.category.name,
        "category_path": category_path,
        "category_order_path": category_order_path(product.category),
        "primary_category_name": category_path[0] if category_path else "",
        "mall_catalog_name": product.mall_catalog.name if product.mall_catalog else None,
        "image_url": listing_image_url(image_url, image_revision),
        "image_urls": [listing_image_url(url, image_revision) for url in image_sources[:4]],
        "is_discount": bool(product.is_discount),
        "is_custom_product": bool(product.is_custom_product),
        "commodity": product.commodity_info if isinstance(product.commodity_info, dict) else None,
        "product_attribute": product_attribute,
        "is_commodity": bool(isinstance(product.commodity_info, dict) and product.commodity_info.get("id")),
        "commodity_values": (
            product.commodity_info.get("commodityValues")
            if isinstance(product.commodity_info, dict)
            and isinstance(product.commodity_info.get("commodityValues"), dict)
            else {}
        ),
        "commodity_value_labels": (
            product.commodity_info.get("commodityValueLabels")
            if isinstance(product.commodity_info, dict)
            and isinstance(product.commodity_info.get("commodityValueLabels"), dict)
            else {}
        ),
    })
    if price_preference is not None:
        result.update(product_price_fields(
            product,
            price_preference,
            configured=price_preference_configured,
        ))
    return result


def _commodity_member_sort_key(product):
    info = product.commodity_info if isinstance(product.commodity_info, dict) else {}
    binding_order = info.get("bindingSortOrder")
    if binding_order in (None, ""):
        binding_order = info.get("sortOrder")
    try:
        binding_order = int(binding_order)
    except (TypeError, ValueError):
        binding_order = 0
    return (
        binding_order,
        float(product.category.display_order or 0),
        str(product.full_name or product.name or ""),
        product.id,
    )


def _commodity_representative_product(products):
    rows = list(products or [])
    for product in rows:
        info = product.commodity_info if isinstance(product.commodity_info, dict) else {}
        if info.get("isRepresentative") is True or info.get("is_representative") is True:
            return product
    for product in rows:
        info = product.commodity_info if isinstance(product.commodity_info, dict) else {}
        representative_id = info.get("representativeProductId") or info.get("representative_product_id")
        try:
            if representative_id and int(representative_id) == int(product.product_archive_id or 0):
                return product
        except (TypeError, ValueError):
            continue
    return rows[0] if rows else None


def _positive_price_values(values):
    """Exclude missing/zero tiers before calculating an aggregate minimum."""
    return [value for value in values if value is not None and Decimal(str(value)) > 0]


def _positive_min_price(values):
    values = _positive_price_values(values)
    return scalar(min(values)) if values else None


def commodity_card_out(products, price_preference=None, price_preference_configured=False):
    """Build one mall card from the products bound to a product-archive commodity."""
    rows = sorted(list(products or []), key=_commodity_member_sort_key)
    if not rows:
        return None
    representative = _commodity_representative_product(rows)
    members = [product_summary_out(
        item,
        price_preference,
        price_preference_configured,
    ) for item in rows]
    info = representative.commodity_info if isinstance(representative.commodity_info, dict) else {}
    prices = _positive_price_values(item.guide_price for item in rows)
    first = dict(product_summary_out(
        representative,
        price_preference,
        price_preference_configured,
    ))
    first.update({
        "name": info.get("shortName") or info.get("name") or first.get("name") or "商品",
        "short_name": info.get("shortName") or info.get("name") or "",
        "full_name": info.get("name") or first.get("full_name") or "",
        "model": "",
        "brand": "",
        "guide_price": scalar(min(prices)) if prices else None,
        "a1_price": _positive_min_price(item.a1_price for item in rows),
        "salesperson_price": _positive_min_price(item.salesperson_price for item in rows),
        "dealer_price": _positive_min_price(item.dealer_price for item in rows),
        "budget_price": _positive_min_price(item.budget_price for item in rows),
        "market_reference_price": _positive_min_price(item.market_reference_price for item in rows),
        "commodity": info,
        "is_commodity": True,
        "status": "active",
        "commodity_products": members,
    })
    if price_preference is not None:
        priced_members = [
            item for item in members
            if item.get("display_price") is not None
            and Decimal(str(item["display_price"])) > 0
        ]
        if priced_members:
            lowest = min(priced_members, key=lambda item: Decimal(str(item["display_price"])))
            first.update({
                "display_price": lowest["display_price"],
                "display_price_label": lowest["display_price_label"],
                "display_price_type": lowest["display_price_type"],
                "display_price_adjustment": lowest["display_price_adjustment"],
                "display_price_floor_applied": lowest["display_price_floor_applied"],
                # A commodity card is an aggregate whose visible price may
                # belong to a member other than the representative product.
                # Only concrete member rows may carry a solution override.
                "solution_price_override": None,
            })
    return first


def product_out(
    product,
    detail=False,
    show_sensitive=True,
    price_preference=None,
    price_preference_configured=False,
):
    result = model_dict(product, [
        "id", "product_archive_id", "kingdee_code", "sku", "name", "full_name", "category_id", "mall_catalog_id", "brand", "model", "description",
        "usage_guide", "specs", "archive_parameters", "unit", "lifecycle", "packaging_method", "configuration_info",
        "has_installation_fee", "installation_fee", "has_debugging_fee", "debugging_fee",
        "guide_price", "a1_price", "a0_price", "bom_price", "salesperson_price", "dealer_price", "budget_price", "market_reference_price", "status", "sort_order", "tags", "is_discount", "discount_origin_product_id", "is_custom_product", "custom_origin_product_id", "commodity_info", "created_at", "updated_at",
    ])
    media_rows = sorted(product.media.all(), key=lambda item: (int(item.sort_order or 0), item.id))
    image_url = next((item.url for item in media_rows if item.type == "image"), None)
    image_revision = _archive_image_revision(product)
    cover = card_cover_fields(product, media_rows)
    cover["card_cover_image_url"] = listing_image_url(cover["card_cover_image_url"], image_revision)
    result.update(cover)
    hidden_local_category = (
        (product.is_discount or product.is_custom_product)
        and clean_category_name(product.category.name) == "未分类"
    )
    category_path = [] if hidden_local_category else product_category_path(product)
    result.update({
        # ``name`` is the mall product's short name. Expose the explicit alias
        # as well so consumers do not have to infer it from the display name.
        "short_name": product.name or "",
        "category_name": "" if hidden_local_category else product.category.name,
        "category_path": category_path,
        "category_order_path": category_order_path(product.category),
        "primary_category_name": category_path[0] if category_path else "",
        "mall_catalog_name": product.mall_catalog.name if product.mall_catalog else None,
        "image_url": listing_image_url(image_url, image_revision),
        "image_preview_url": preview_image_url(image_url, image_revision),
        "media": [product_media_out(item, image_revision) for item in media_rows],
        "attributes": [model_dict(item, ["id", "attr_key", "attr_value", "attr_group", "sort_order"]) for item in product.attributes.all()],
        "customization_config": product.customization_config,
        "archive_parameters": effective_archive_parameters(product.archive_parameters, product.specs),
        "commodity": product.commodity_info if isinstance(product.commodity_info, dict) else None,
        "is_commodity": bool(isinstance(product.commodity_info, dict) and product.commodity_info.get("id")),
    })
    if price_preference is not None:
        result.update(product_price_fields(
            product,
            price_preference,
            configured=price_preference_configured,
        ))
    if result["is_commodity"]:
        result["status"] = "active"
    if detail and result["is_commodity"]:
        from .models import Product

        members = list(Product.objects.filter(
            is_deleted=False,
            commodity_info__id=product.commodity_info.get("id"),
        ).select_related(
            "category", "category__parent", "category__parent__parent", "category__parent__parent__parent", "mall_catalog",
        ).prefetch_related("media").order_by("id"))
        members.sort(key=_commodity_member_sort_key)
        result["commodity_products"] = [product_summary_out(
            item,
            price_preference,
            price_preference_configured,
        ) for item in members]
    allowed_permissions = None if show_sensitive is True else set(show_sensitive or [])
    for field, permission in PRODUCT_SENSITIVE_FIELDS.items():
        if allowed_permissions is None or "*" in allowed_permissions or permission in allowed_permissions:
            result[field] = scalar(getattr(product, field))
    return result


def _opportunity_owner_name(opportunity):
    if opportunity.source_opportunity_id and (not opportunity.owner_id or opportunity.crm_owner_override_id):
        if opportunity.crm_owner_name:
            return opportunity.crm_owner_name
    return opportunity.owner.name if opportunity.owner_id else "未分配"


def opportunity_out(opportunity, detail=False):
    fields = [
        "id", "source_opportunity_id", "source_customer_id", "name", "customer_name", "stage", "crm_status", "owner_id", "created_by_id", "department_id", "participants", "order_type",
        "project_start_date", "project_end_date", "expected_close_date", "expected_amount", "our_amount",
        "solution_amount", "own_product_a1_total",
        "success_rate", "key_contact", "is_favorite", "is_pinned", "presales_completed", "crm_synced_at", "created_at", "updated_at",
    ]
    if detail:
        fields += [
            "project_overview", "requirement_description", "classroom_count", "current_stage_description",
            "our_situation", "our_products", "cannot_participate_reason", "competitor_info", "dealer_info",
            "participant_names", "source_department", "customer_province", "customer_city", "lead_source",
            "opportunity_source", "lecai_announcement_id", "project_time", "expected_completion_start_date",
            "deadline_must_finish", "crm_total_amount", "bid_time", "bid_remark", "win_record",
            "contract_attachments", "contract_info", "failure_reason", "project_situation", "bid_control_level",
            "bid_score_level", "bid_strategy", "integration_work_types", "integration_engineering_area",
            "integration_wiring_classrooms", "integration_equipment_classrooms", "integration_furniture_classrooms",
            "cable_included", "cable_participatable", "cable_not_participate_reason", "crm_raw_snapshot",
        ]
    result = model_dict(opportunity, fields)
    result.update({
        "owner_name": _opportunity_owner_name(opportunity),
        "owner_user_id": str(opportunity.owner.auth_user_id or "") if opportunity.owner_id else "",
        "department_name": opportunity.department.name if opportunity.department else None,
        "is_history": opportunity.is_history,
        "solution_count": (
            opportunity.solution_count
            if hasattr(opportunity, "solution_count")
            else opportunity.solutions.filter(is_deleted=False, review_status="approved").values("repository_id").distinct().count()
        ),
    })
    return result


def opportunity_summary_out(opportunity):
    result = model_dict(opportunity, OPPORTUNITY_SUMMARY_FIELDS)
    result.update({
        "owner_name": _opportunity_owner_name(opportunity),
        "is_history": opportunity.is_history,
        "is_local": not bool(opportunity.source_opportunity_id),
        "solution_count": (
            opportunity.solution_count
            if hasattr(opportunity, "solution_count")
            else opportunity.solutions.filter(is_deleted=False, review_status="approved").exists()
        ),
        "solution_id": getattr(opportunity, "solution_id", None),
        "personal_draft_solution_id": getattr(opportunity, "personal_draft_solution_id", None),
    })
    return result


def solution_item_out(item):
    snapshot = dict(item.snapshot_json or {})
    is_custom_option_product = bool(snapshot.get("custom_option_product"))
    match_resolution = snapshot.get("manual_match_resolution")
    retained_fields = {
        str(field)
        for field in (
            match_resolution.get("retained_fields", [])
            if isinstance(match_resolution, dict)
            else []
        )
    }
    if item.product and not is_custom_option_product:
        if "name" not in retained_fields:
            snapshot["name"] = item.product.name
        for field in (
            "full_name", "kingdee_code", "lifecycle", "packaging_method", "configuration_info",
            "has_installation_fee", "installation_fee", "has_debugging_fee", "debugging_fee",
            # Keep basic display metadata current for older rows whose option
            # snapshot was created before model/brand were persisted there.
            "model", "brand", "unit",
        ):
            match_field = "name" if field == "full_name" else field
            if match_field in retained_fields:
                continue
            value = getattr(item.product, field, "")
            if value:
                snapshot[field] = value
    if item.product and not is_custom_option_product and "parameter" not in retained_fields and not snapshot.get("archive_parameters"):
        product_parameters = effective_archive_parameters(item.product.archive_parameters, item.product.specs)
        if product_parameters:
            snapshot["archive_parameters"] = product_parameters
    if item.product and not is_custom_option_product and "parameter" not in retained_fields and not snapshot.get("usage_guide") and item.product.usage_guide:
        snapshot["usage_guide"] = item.product.usage_guide
    if item.product and not is_custom_option_product:
        # Category ownership follows the current product archive hierarchy. Old
        # snapshots may contain a stale level-one category from an earlier sync.
        refresh_category_snapshot(snapshot, item.product.category)
    result = {
        **model_dict(item, [
            "id", "solution_id", "product_id", "quantity", "unit_price", "discount", "subtotal",
            "cost_price", "a1_unit_price", "dealer_unit_price", "actual_factory_unit_price",
            "dealer_margin_rate", "budget_audit_margin_rate", "bid_unit_price", "bid_adjustment",
            "remark", "sort_order", "classroom_type", "lineage_key", "created_at", "updated_at",
        ]),
        "snapshot_json": snapshot,
        "product_name": snapshot.get("name") or (item.product.name if item.product else ""),
    }
    result["lineage_key"] = str(item.lineage_key)
    from .solution_admin_prices import PRICE_SOURCES, effective_unit_price
    result.update({field: scalar(effective_unit_price(item, field)) for field in PRICE_SOURCES})
    return result


def solution_out(solution, detail=False):
    opportunity_snapshot = (
        solution.opportunity_snapshot
        if isinstance(solution.opportunity_snapshot, dict)
        else {}
    )
    result = {
        **model_dict(solution, [
            "id", "opportunity_id", "name", "status", "discount", "sales_margin_rate", "dealer_margin_rate",
            "budget_discount_rate", "a1_total", "dealer_total", "bid_price", "budget_price", "bid_adjusted_total",
            "total_amount", "total_cost", "remark", "change_description", "is_current",
            "repository_id", "version_no", "base_version_id", "review_status", "submitted_at",
            "reviewed_at", "review_comment", "created_at", "updated_at",
            "quote_targets", "auxiliary_fees", "created_by_id",
        ]),
        "opportunity_name": solution.opportunity.name,
        "opportunity_order_type": (
            solution.opportunity.order_type
            if solution.opportunity.source_opportunity_id
            else opportunity_snapshot.get("order_type") or solution.opportunity.order_type
        ),
        "customer_name": solution.opportunity.customer_name,
        "source_opportunity_id": solution.opportunity.source_opportunity_id,
        "opportunity_presales_completed": bool(solution.opportunity.presales_completed),
        "classroom_configs": solution.classroom_configs or {},
        "quote_units": solution.quote_units or [],
        "item_count": solution.items.count(),
        "created_by_name": solution.created_by.name if solution.created_by else None,
        "submitted_by_name": solution.submitted_by.name if solution.submitted_by else None,
        "reviewed_by_name": solution.reviewed_by.name if solution.reviewed_by else None,
        "base_version_no": solution.base_version.version_no if solution.base_version else None,
    }
    raw_targets = solution.quote_targets if isinstance(solution.quote_targets, dict) else {}
    result["quote_targets"] = {
        group_key: {
            field: raw_targets.get(group_key, {}).get(field)
            for field in (("amount", "margin") if group_key != "budget" else ("amount",))
        }
        for group_key in ("salesperson", "dealer", "budget")
        if isinstance(raw_targets.get(group_key), dict)
    }
    salesperson_targets = raw_targets.get("salesperson")
    if isinstance(salesperson_targets, dict) and "auxiliary_amount" in salesperson_targets:
        result["quote_targets"]["salesperson"]["auxiliary_amount"] = salesperson_targets["auxiliary_amount"]
    if "classroom_count" in raw_targets:
        result["quote_targets"]["classroom_count"] = raw_targets.get("classroom_count")
    if "fee" in raw_targets:
        result["quote_targets"]["fee"] = raw_targets.get("fee")
    if detail:
        from .solution_public_fees import public_fee_state
        result["public_auxiliary_fees"] = public_fee_state(solution)
        result["auxiliary_fees"] = result["public_auxiliary_fees"]["auxiliary_fees"]
        result["items"] = [
            solution_item_out(item)
            for item in solution.items.select_related(
                "product", "product__category", "product__category__parent", "product__category__parent__parent", "product__category__parent__parent__parent",
            ).order_by("sort_order", "id")
        ]
        from .views_sales import _classroom_count, _is_product_order_type, _solution_order_type
        product_business = _is_product_order_type(_solution_order_type(solution))
        for field in ("a0", "bom"):
            result[f"{field}_total"] = float(sum((
                Decimal(str(row.get(f"{field}_unit_price") or 0)) * Decimal(str(row["quantity"]))
                * (1 if product_business else _classroom_count(solution, row["classroom_type"]))
                for row in result["items"]
            ), Decimal("0")).quantize(Decimal("0.01")))
        result["opportunity_snapshot"] = solution.opportunity_snapshot or {}
    result["repository_id"] = str(solution.repository_id)
    return result


def task_out(task):
    workflow_labels = {
        "presales_apply": "售前申请",
        "requirement_confirm": "需求确认",
        "solution_design": "方案设计",
        "quotation_review": "报价评审",
        "delivery_handover": "交付移交",
    }
    return {
        **model_dict(task, [
            "id", "opportunity_id", "title", "content", "due_date", "priority", "status", "task_type",
            "reference_type", "reference_id", "workflow_node", "reject_count", "redo_count", "created_by_id",
            "assigned_to_id", "created_at", "updated_at",
        ]),
        "history": task.history or [],
        "creator_name": task.created_by.name if task.created_by else None,
        "assignee_name": task.assigned_to.name if task.assigned_to else None,
        "created_by_name": task.created_by.name if task.created_by else None,
        "assigned_to_name": task.assigned_to.name if task.assigned_to else None,
        "opportunity_name": task.opportunity.name if task.opportunity else None,
        "customer_name": task.opportunity.customer_name if task.opportunity else None,
        "workflow_node_label": workflow_labels.get(task.workflow_node, ""),
    }


def temp_product_optional_product_map(products):
    archive_ids = {
        product_archive_id
        for product in products
        for product_archive_id in normalize_optional_product_archive_ids(
            product.optional_product_archive_ids,
            validate=False,
        )
    }
    if not archive_ids:
        return {}
    return {
        row.product_archive_id: row
        for row in Product.objects.filter(
            product_archive_id__in=archive_ids,
            is_deleted=False,
        ).only("product_archive_id", "name", "full_name", "model")
    }


def temp_product_out(product, optional_product_map=None):
    target_category_path = category_path(product.target_category)
    result = model_dict(product, [
        "id", "name", "product_type", "full_name", "kingdee_code", "lifecycle", "packaging_method", "configuration_info",
        "gross_weight",
        "sku", "model", "brand", "category", "target_category_id", "target_mall_catalog_id",
        "unit", "supplier", "purchase_cycle", "guide_price", "cost_price", "tags", "usage_guide", "description",
        "specs", "archive_parameters", "internal_remark", "image_url", "converted", "converted_product_id",
        "converted_product_archive_id", "conversion_status",
        "conversion_note", "conversion_requested_at", "conversion_review_note", "conversion_reviewed_at", "remark",
        "created_by_id", "created_at", "updated_at",
    ])
    optional_ids = normalize_optional_product_archive_ids(
        product.optional_product_archive_ids,
        validate=False,
    )
    if optional_product_map is None:
        optional_product_map = temp_product_optional_product_map([product])
    optional_products = []
    for product_archive_id in optional_ids:
        related = optional_product_map.get(product_archive_id)
        if related is None:
            continue
        optional_products.append({
            "id": product_archive_id,
            "name": related.name,
            "short_name": related.name,
            "full_name": related.full_name,
            "model": related.model,
        })
    result.update({
        "category_path": target_category_path,
        "category_order_path": category_order_path(product.target_category),
        "primary_category_name": target_category_path[0] if target_category_path else "",
        "package_size": normalize_package_size(product.package_size),
        "optional_product_archive_ids": optional_ids,
        "optional_products": optional_products,
        "attrs": product.attrs or [],
        "customization_config": product.customization_config,
        "archive_parameters": effective_archive_parameters(product.archive_parameters, product.specs),
        "image_urls": image_urls(product.image_url),
        "creator_name": product.created_by.name if product.created_by else None,
        "conversion_requester_name": product.conversion_requested_by.name if product.conversion_requested_by else None,
        "conversion_reviewer_name": product.conversion_reviewed_by.name if product.conversion_reviewed_by else None,
    })
    return result


def cart_item_out(item, price_preference=None, price_preference_configured=False):
    snapshot = dict(item.snapshot_json or {})
    is_custom_option_product = bool(snapshot.get("custom_option_product"))
    # Cart contents are live selections, so synced archive identity should stay current.
    if item.product and not is_custom_option_product:
        product = item.product
        snapshot["name"] = product.name
        snapshot["short_name"] = product.name
        snapshot["a0_price"] = scalar(product.a0_price)
        snapshot["bom_price"] = scalar(product.bom_price)
        for field in (
            "full_name", "kingdee_code", "lifecycle", "packaging_method", "configuration_info",
        ):
            value = getattr(product, field, "")
            if value:
                snapshot[field] = value
        for field in ("brand", "model", "sku", "unit"):
            value = getattr(product, field, "")
            if value:
                snapshot[field] = value
        hidden_local_category = (
            (product.is_discount or product.is_custom_product)
            and product.category
            and clean_category_name(product.category.name) == "未分类"
        )
        snapshot["category_name"] = "" if hidden_local_category else (product.category.name if product.category else snapshot.get("category_name", ""))
        if product.category and not hidden_local_category:
            refresh_category_snapshot(snapshot, product.category)
        elif hidden_local_category:
            snapshot["category_path"] = []
            snapshot.pop("category_order_path", None)
        if not snapshot.get("image_url") and not snapshot.get("image_urls"):
            media = next((media for media in product.media.all() if media.type == "image"), None)
            if media:
                snapshot["image_url"] = listing_image_url(media.url)
    unit_price = item.unit_price if item.unit_price is not None else (item.product.guide_price if item.product else Decimal("0"))
    result = {
        **model_dict(item, ["id", "product_id", "quantity", "unit_price", "selected", "created_at", "updated_at"]),
        "sku_attrs": item.sku_attrs or [],
        "snapshot_json": snapshot,
        "product_name": snapshot.get("name") or (item.product.name if item.product else ""),
        "product_short_name": snapshot.get("short_name") or snapshot.get("name") or (item.product.name if item.product else ""),
        "product_full_name": snapshot.get("full_name") or "",
        "product_brand": snapshot.get("brand") or "",
        "product_model": snapshot.get("model") or "",
        "product_sku": snapshot.get("sku") or (item.product.sku if item.product else ""),
        "image_url": snapshot.get("image_url") or snapshot.get("image_preview_url"),
        "subtotal": float(unit_price * item.quantity),
    }
    # Older cart rows may have a null unit price. Return the current guide
    # price so both the cart page and solution picker can render a usable row.
    result["unit_price"] = float(unit_price)
    if price_preference is not None and item.product:
        display = product_price_fields(
            item.product,
            price_preference,
            configured=price_preference_configured,
        )
        display_unit_price = display.get("display_price")
        if display_unit_price is not None:
            option_delta = Decimal(str(
                snapshot.get("option_display_price_delta")
                if snapshot.get("option_display_price_delta") is not None
                else snapshot.get("option_price_delta") or 0
            ))
            display_unit_price = (
                Decimal(str(display_unit_price)) + option_delta
            ).quantize(Decimal("0.01"))
            display["display_price"] = float(display_unit_price)
            display["display_subtotal"] = float(display_unit_price * item.quantity)
        else:
            display["display_subtotal"] = None
        result.update(display)
    return result
