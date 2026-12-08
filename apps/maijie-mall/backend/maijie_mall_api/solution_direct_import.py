"""Price defaults exclusive to unmatched, explicitly direct-entry Excel rows."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation


PRICE_FIELDS = (
    "unit_price", "dealer_unit_price", "actual_factory_unit_price",
    "bid_unit_price", "dealer_margin_rate", "budget_audit_margin_rate",
)


def _number(value):
    if value in (None, ""):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def apply_direct_import_price_defaults(row, *, is_product_business=False):
    """Fill absent quotes, never overwrite a real price (including zero).

    Project sales anchors on the uploaded budget unit price; product sales
    anchors on its uploaded final quote. A1 and all catalogue data stay intact.
    The omission metadata must also be updated, otherwise the editor still
    renders the inferred bid/rates as empty cells.
    """
    snapshot = row.get("snapshot_json")
    if not isinstance(snapshot, dict) or not (
        snapshot.get("import_direct") is True
        or snapshot.get("import_match_status") == "direct"
    ):
        return False
    if (row.get("product_id") or snapshot.get("temp_product_id")
            or snapshot.get("manual_match_resolution")
            or snapshot.get("import_match_status") in {"matched", "ambiguous", "unmatched"}):
        return False
    overrides = snapshot.get("pricing_overrides")
    overrides = deepcopy(overrides) if isinstance(overrides, dict) else {}
    anchor = _number(
        row.get("actual_factory_unit_price") if is_product_business
        else overrides.get("proposed_budget_unit_price")
    )
    if anchor is None:
        return False

    before = deepcopy(row)
    snapshot = row["snapshot_json"] = deepcopy(snapshot)
    metadata = snapshot.get("_excel_import")
    metadata = deepcopy(metadata) if isinstance(metadata, dict) else {}
    provided = list(metadata.get("provided_fields") or [])
    defaulted = list(metadata.get("defaulted_fields") or [])

    for field, marker in (
        ("unit_price", "recommended"),
        ("dealer_unit_price", "recommended"),
        ("actual_factory_unit_price", "actual"),
        ("bid_unit_price", "dealer_bid"),
    ):
        if field == "bid_unit_price" and _number(overrides.get("proposed_bid_unit_price")) is not None:
            fallback = _number(overrides["proposed_bid_unit_price"])
        else:
            fallback = anchor
        if _number(row.get(field)) is None:
            row[field] = float(fallback)
            if marker not in defaulted:
                defaulted.append(marker)
        if marker not in provided:
            provided.append(marker)

    bid = _number(overrides.get("proposed_bid_unit_price"))
    if bid is None:
        bid = _number(row["bid_unit_price"])
        if not is_product_business:
            overrides["proposed_bid_unit_price"] = float(bid)
    actual = _number(row["actual_factory_unit_price"])
    if not is_product_business:
        for field, marker, cost, sell in (
            ("dealer_margin_rate", "dealer_margin", actual, bid),
            ("budget_audit_margin_rate", "budget_margin", bid, anchor),
        ):
            existing = _number(row.get(field))
            # Persisted rows use zero for an omitted, non-null rate column.
            if existing is None or (existing == 0 and marker not in provided):
                rate = ((sell - cost) / sell * 100) if sell else Decimal("0")
                row[field] = float(rate.quantize(Decimal("0.0001")))
                if marker not in defaulted:
                    defaulted.append(marker)
            if marker not in provided:
                provided.append(marker)

    for snapshot_field, price_field in (
        ("guide_price", "unit_price"),
        ("dealer_price", "dealer_unit_price"),
        ("salesperson_price", "actual_factory_unit_price"),
    ):
        if _number(snapshot.get(snapshot_field)) is None:
            snapshot[snapshot_field] = float(_number(row[price_field]))
    if overrides:
        snapshot["pricing_overrides"] = overrides
    metadata["provided_fields"] = provided
    metadata["defaulted_fields"] = defaulted
    snapshot["_excel_import"] = metadata
    return row != before


def apply_direct_import_payload_defaults(payload, *, is_product_business=False):
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return 0
    return sum(
        apply_direct_import_price_defaults(row, is_product_business=is_product_business)
        for row in payload["items"] if isinstance(row, dict)
    )
