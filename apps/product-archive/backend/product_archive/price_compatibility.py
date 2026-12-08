"""Boundary conversion of retired import-only prices; never a live fallback."""
from copy import deepcopy
from decimal import Decimal

from .price_calculation import COOPERATIVE_PRODUCT_DOMAIN, PRODUCT_AUTO_PRICE_RULES, _finite_decimal


def canonical_legacy_prices(price_info, *, product_domain="", strict=False):
    """Copy a historical/imported source into the standard BOM chain.

    Current cooperative BOM values take precedence if already maintained. The
    caller chooses strict validation for writes so malformed legacy amounts
    cannot be silently discarded. Historical JSON is never changed in place.
    """
    result = deepcopy(price_info) if isinstance(price_info, dict) else {}
    if "a0Base" not in result:
        return result
    raw_base = result.pop("a0Base")
    base = _finite_decimal(raw_base)
    bom = _finite_decimal(result.get("bomPrice"))
    if product_domain == COOPERATIVE_PRODUCT_DOMAIN and bom is not None:
        return result
    if base is None:
        if strict and raw_base not in (None, ""):
            raise ValueError("旧A0价格无效，请先核对价格迁移")
        return result
    if strict and product_domain != COOPERATIVE_PRODUCT_DOMAIN:
        raise ValueError("旧A0价格不属于合作设备，请先核对价格迁移")
    if strict and (base < 0 or base >= Decimal("1e18") or base != base.quantize(Decimal("0.01"))):
        raise ValueError("旧A0价格超出BOM有效范围或精度，请先核对价格迁移")
    result.update(bomPrice=raw_base, a0Factor=1)
    return result


def canonical_price_snapshot(snapshot, *, product_domain=""):
    """Return a response/publication copy using standard source field names."""
    result = deepcopy(snapshot)
    for side in ("before", "after"):
        result[side] = canonical_legacy_prices(result.get(side), product_domain=product_domain)
        for key, _, _ in PRODUCT_AUTO_PRICE_RULES:
            result[side].pop(key, None)
    result["changedKeys"] = [key for key in result.get("changedKeys", []) if key != "a0Base"]
    return result


def preserve_legacy_prices_for_save(existing, incoming, *, product_domain=""):
    """Retire a trusted stored key before applying an ordinary product edit."""
    if not isinstance(existing, dict) or "a0Base" not in existing:
        return incoming
    canonical = canonical_legacy_prices(existing, product_domain=product_domain, strict=True)
    for key, _, _ in PRODUCT_AUTO_PRICE_RULES:
        canonical.pop(key, None)
    changes = deepcopy(incoming) if isinstance(incoming, dict) else {}
    changes.pop("a0Base", None)
    # PATCH/read-only field preservation can carry the old empty BOM and old
    # factor back unchanged. Keep the migrated values in that case.
    for key in ("bomPrice", "a0Factor"):
        if key in changes and (changes[key] == existing.get(key)
                or (_finite_decimal(changes[key]) is not None
                    and _finite_decimal(changes[key]) == _finite_decimal(existing.get(key)))):
            changes.pop(key)
    return {**canonical, **changes}
