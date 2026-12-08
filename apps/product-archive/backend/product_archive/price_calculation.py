"""Derived product price calculations.

Downstream tiers derive from the approved A1 price. Cooperative equipment uses
BOM for A0, retaining the exact BOM amount at coefficient one. Automatic prices
are never editable sources of truth.
"""

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP


COOPERATIVE_PRODUCT_DOMAIN = "合作设备"


PRODUCT_AUTO_PRICE_RULES = (
    ("a0Auto", "bomPrice", "a0Factor"),
    ("a1Auto", "a0Auto", "a1Factor"),
    ("salespersonAuto", "a1Approved", "salespersonFactor"),
    ("dealerAuto", "salespersonAuto", "dealerFactor"),
    ("budgetAuto", "dealerAuto", "budgetFactor"),
    ("marketAuto", "budgetAuto", "marketFactor"),
)


def _finite_decimal(value):
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).strip().replace(",", "")
    if not raw:
        return None
    try:
        number = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def _json_number(value):
    """Keep API output numeric while avoiding Decimal JSON serialization."""
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def _round_automatic_price(value):
    """Round an automatic price upward at the step for its amount tier."""
    if value < Decimal("10"):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value < Decimal("100"):
        step = Decimal("1")
    elif value < Decimal("1000"):
        step = Decimal("10")
    elif value < Decimal("10000"):
        step = Decimal("100")
    else:
        step = Decimal("1000")
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def calculate_product_auto_prices(price_info, *, product_domain=""):
    """Calculate prices from BOM and the A1 hand price.

    A missing source price or a zero coefficient breaks that branch of the
    chain. Cooperative equipment with a BOM and coefficient one retains the
    exact BOM amount. Other derived values below 10 retain two-decimal financial
    rounding; larger values round upward by their amount tier. Client-supplied
    automatic values are ignored, even when an upstream value is unavailable.
    """
    source = price_info if isinstance(price_info, dict) else {}
    cooperative_bom = product_domain == COOPERATIVE_PRODUCT_DOMAIN and _finite_decimal(source.get("bomPrice")) is not None
    result = {automatic_key: "" for automatic_key, _, _ in PRODUCT_AUTO_PRICE_RULES}
    for automatic_key, source_key, factor_key in PRODUCT_AUTO_PRICE_RULES:
        amount = _finite_decimal(
            result.get(source_key) if source_key in result else source.get(source_key)
        )
        factor = _finite_decimal(source.get(factor_key))
        if amount is None or factor is None or factor == 0:
            continue
        result[automatic_key] = _json_number(amount if automatic_key == "a0Auto" and cooperative_bom and factor == 1
                                            else _round_automatic_price(amount / factor))
    return result


def with_calculated_product_auto_prices(price_info, *, product_domain=""):
    """Return a price payload with stale/client-supplied automatic values replaced."""
    result = dict(price_info) if isinstance(price_info, dict) else {}
    result.pop("a0Base", None)
    result.update(calculate_product_auto_prices(result, product_domain=product_domain))
    return result
