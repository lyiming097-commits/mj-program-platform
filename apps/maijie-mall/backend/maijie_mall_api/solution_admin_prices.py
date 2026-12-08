"""Private scheme cost snapshots; archive prices are never written back."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .api_utils import ApiError, can_manage


PRICE_SOURCES = {"a0_unit_price": "a0_price", "bom_unit_price": "bom_price"}
PRIVATE_KEYS = frozenset({
    *PRICE_SOURCES, *PRICE_SOURCES.values(), "a0_total", "bom_total",
    "a0Total", "bomTotal", "a0UnitPrice", "bomUnitPrice", "a0Auto", "bomPrice",
    "raw_cells", "tax_cost",
})


def without_admin_prices(value):
    if isinstance(value, dict):
        # Version comparison records store field names as values.
        field = str(value.get("field") or "").rsplit(".", 1)[-1]
        if field in PRIVATE_KEYS:
            return None
        return {key: without_admin_prices(item) for key, item in value.items() if key not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [without_admin_prices(item) for item in value if not (
            isinstance(item, dict) and str(item.get("field") or "").rsplit(".", 1)[-1] in PRIVATE_KEYS
        )]
    return value


def effective_unit_price(item, field):
    value = getattr(item, field, None)
    if value is not None:
        return value
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    if isinstance(snapshot.get("operation_statistics_import"), dict):
        source_value = snapshot.get(PRICE_SOURCES[field])
        try:
            if source_value not in (None, ""):
                price = Decimal(str(source_value))
                if price.is_finite() and Decimal("0") <= price <= Decimal("9999999999.99"):
                    return price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, TypeError, ValueError):
            pass
    return getattr(item.product, PRICE_SOURCES[field], None) if item.product_id else None


def price_snapshot(item):
    """Trusted costs and identity only; avoid serializing media/category trees."""
    return {
        "id": item.pk, "lineage_key": str(item.lineage_key),
        "product_id": item.product_id, "snapshot_json": item.snapshot_json,
        "a1_unit_price": item.a1_unit_price, "cost_price": item.cost_price,
        **{field: effective_unit_price(item, field) for field in PRICE_SOURCES},
    }


def _price(value):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0 or amount > Decimal("9999999999.99"):
            raise ValueError
        return amount.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ApiError("A0/BOM 单价格式无效，须为不小于 0 的金额", 422, "INVALID_ADMIN_PRICE") from exc


def _identity(row):
    snapshot = row.get("snapshot_json") or {}
    if not isinstance(snapshot, dict):
        raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
    return (
        str(row.get("product_id") or ""),
        str(snapshot.get("temp_product_id") or ""),
        bool(snapshot.get("custom_option_product")),
    )


def row_price_values(row, *, product=None, previous=None, can_edit=False):
    """Omitted private fields retain the trusted row; a new product uses archive prices."""
    previous = previous if previous and _identity(previous) == _identity(row) else None
    values = {}
    for field, source in PRICE_SOURCES.items():
        if can_edit and field in row:
            value = _price(row[field])
            values[field] = value if value is not None else getattr(product, source, None)
        elif previous and previous.get(field) not in (None, ""):
            values[field] = _price(previous[field])
        else:
            values[field] = getattr(product, source, None) if product else None
    return values


def normalize_payload_prices(payload, user, previous_rows=()):
    """Used by personal drafts/templates, including saves by non-admin editors."""
    from .models import Product

    rows = payload.get("items") or []
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ApiError("商品清单格式无效或超过 5000 条", 422, "VALIDATION_ERROR")
    product_ids = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("snapshot_json") or {}, dict):
            raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
        if row.get("product_id"):
            product_ids.add(int(row["product_id"]))
    products = {str(product.pk): product for product in Product.objects.filter(
        pk__in=product_ids,
        is_deleted=False,
    )}
    previous = {}
    for row in previous_rows:
        if isinstance(row, dict):
            for key in (row.get("lineage_key"), row.get("id")):
                if key is not None:
                    previous[str(key)] = row
    allowed = can_manage(user)
    from .solution_a1_prices import can_edit_a1, row_a1_values, visible_temp_products
    a1_allowed = can_edit_a1(user)
    temporary = visible_temp_products(user, rows)
    # New classroom/template copies get new row IDs. Resolve their hidden
    # costs from a readable server snapshot rather than client-supplied prices.
    template_sources = {}
    template_ids = {
        int(source["template_id"])
        for row in rows
        if isinstance(source := (row.get("snapshot_json") or {}).get("_scheme_price_source"), dict)
        and source.get("template_id")
    }
    if template_ids:
        from django.db.models import Q
        from .models import SolutionTemplate
        for template in SolutionTemplate.objects.filter(
            pk__in=template_ids, is_deleted=False,
        ).filter(Q(scope="company") | Q(scope="personal", owner=user)):
            template_sources[str(template.pk)] = {
                str(source.get("lineage_key") or source.get("id")): source
                for source in (template.payload or {}).get("items", []) if isinstance(source, dict)
            }
    for row in rows:
        if not isinstance(row, dict):
            continue
        old = previous.get(str(row.get("lineage_key"))) or previous.get(str(row.get("id")))
        source = (row.get("snapshot_json") or {}).get("_scheme_price_source")
        if old is None and isinstance(source, dict):
            source_rows = template_sources.get(str(source.get("template_id")), {}) if source.get("template_id") else previous
            old = source_rows.get(str(source.get("lineage_key")))
        values = row_price_values(row, product=products.get(str(row.get("product_id"))), previous=old, can_edit=allowed)
        values.update(row_a1_values(
            row, product=products.get(str(row.get("product_id"))),
            temporary=temporary.get(str((row.get("snapshot_json") or {}).get("temp_product_id"))),
            previous=old, allowed=a1_allowed,
        ))
        if not a1_allowed:
            snapshot = dict(row.get("snapshot_json") or {})
            # These compatibility values must not become a second write path.
            snapshot.update(a1_price=float(values["a1_unit_price"]) if values["a1_unit_price"] is not None else None,
                            cost_price=float(values["cost_price"]) if values["cost_price"] is not None else None)
            row["snapshot_json"] = snapshot
        if not allowed:
            row["snapshot_json"] = without_admin_prices(row.get("snapshot_json") or {})
            # Hidden price provenance comes from the trusted stored row, never
            # from fields supplied by a non-admin browser.
            if old and _identity(old) == _identity(row):
                from .price_lookup import SOURCE_KEY
                old_sources = (old.get("snapshot_json") or {}).get(SOURCE_KEY)
                if isinstance(old_sources, dict):
                    private_sources = {field: old_sources[field] for field in PRICE_SOURCES
                                       if field in old_sources and old.get(field) not in (None, "")
                                       and _price(old[field]) == values[field]}
                    if private_sources:
                        sources = row["snapshot_json"].get(SOURCE_KEY)
                        row["snapshot_json"][SOURCE_KEY] = {**(sources if isinstance(sources, dict) else {}), **private_sources}
        row.update({key: float(value) if value is not None else None for key, value in values.items()})
        # A missing upstream price remains unset until the archive supplies it.
        # Non-null snapshots (including zero) preserve scheme overrides.
        row["snapshot_json"] = row.get("snapshot_json") or {}
    return payload
