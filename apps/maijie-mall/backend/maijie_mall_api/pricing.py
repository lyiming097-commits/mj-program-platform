from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from .models import MallPricePreference


MONEY_PRECISION = Decimal("0.01")
PERCENT_MIN = Decimal("-100.00")
PERCENT_MAX = Decimal("1000.00")
DISPLAY_DURATION_DEFAULT_MINUTES = 10
DISPLAY_DURATION_MIN_MINUTES = 1
DISPLAY_DURATION_MAX_MINUTES = 1440
PRICE_TYPE_CONFIG = {
    MallPricePreference.PRICE_MARKET_REFERENCE: {
        "label": "媒体价格",
        "product_field": "market_reference_price",
        "adjustment_field": "market_reference_adjustment",
        "solution_field": None,
    },
    MallPricePreference.PRICE_BUDGET: {
        "label": "预算价",
        "product_field": "budget_price",
        "adjustment_field": "budget_adjustment",
        "solution_field": None,
    },
    MallPricePreference.PRICE_DEALER: {
        "label": "经销商价",
        "product_field": "dealer_price",
        "adjustment_field": "dealer_adjustment",
        "solution_field": "dealer_unit_price",
    },
    MallPricePreference.PRICE_SALESPERSON: {
        "label": "业务员推荐出厂价",
        "product_field": "salesperson_price",
        "adjustment_field": "salesperson_adjustment",
        "solution_field": "actual_factory_unit_price",
    },
    MallPricePreference.PRICE_A1: {
        "label": "A1价格",
        "product_field": "a1_price",
        "adjustment_field": "a1_adjustment",
        "solution_field": None,
    },
}
TEMPORARY_PRICE_TYPES = {
    MallPricePreference.PRICE_BUDGET,
    MallPricePreference.PRICE_DEALER,
    MallPricePreference.PRICE_SALESPERSON,
    MallPricePreference.PRICE_A1,
}
DISPLAY_DURATION_PRICE_TYPES = tuple(
    price_type
    for price_type in PRICE_TYPE_CONFIG
    if price_type != MallPricePreference.PRICE_MARKET_REFERENCE
)


def default_price_preference():
    return MallPricePreference(
        price_type=MallPricePreference.PRICE_MARKET_REFERENCE,
        market_reference_adjustment=Decimal("0"),
        budget_adjustment=Decimal("0"),
        dealer_adjustment=Decimal("0"),
        salesperson_adjustment=Decimal("0"),
        a1_adjustment=Decimal("0"),
        display_duration_minutes=DISPLAY_DURATION_DEFAULT_MINUTES,
    )


def user_price_preference(user):
    try:
        preference = user.mall_price_preference
    except MallPricePreference.DoesNotExist:
        return default_price_preference(), False
    if preference.price_type in TEMPORARY_PRICE_TYPES:
        now = timezone.now()
        if preference.display_expires_at is None:
            duration = display_duration_values(preference).get(
                preference.price_type,
                DISPLAY_DURATION_DEFAULT_MINUTES,
            )
            preference.display_expires_at = now + timedelta(minutes=duration)
            preference.save(update_fields=["display_expires_at", "updated_at"])
        elif preference.display_expires_at <= now:
            preference.price_type = MallPricePreference.PRICE_MARKET_REFERENCE
            preference.display_expires_at = None
            preference.save(update_fields=["price_type", "display_expires_at", "updated_at"])
    return preference, True


def display_duration_values(preference):
    legacy_duration = getattr(preference, "display_duration_minutes", None)
    try:
        legacy_duration = int(legacy_duration or DISPLAY_DURATION_DEFAULT_MINUTES)
    except (TypeError, ValueError):
        legacy_duration = DISPLAY_DURATION_DEFAULT_MINUTES
    saved_durations = getattr(preference, "display_durations_minutes", None) or {}
    if not isinstance(saved_durations, dict):
        saved_durations = {}
    durations = {}
    for price_type in DISPLAY_DURATION_PRICE_TYPES:
        raw_duration = saved_durations.get(price_type, legacy_duration)
        try:
            duration = int(raw_duration)
        except (TypeError, ValueError):
            duration = DISPLAY_DURATION_DEFAULT_MINUTES
        durations[price_type] = max(
            DISPLAY_DURATION_MIN_MINUTES,
            min(DISPLAY_DURATION_MAX_MINUTES, duration),
        )
    return durations


def preference_adjustment(preference, price_type=None):
    selected_type = price_type or preference.price_type
    config = PRICE_TYPE_CONFIG.get(selected_type, PRICE_TYPE_CONFIG[MallPricePreference.PRICE_MARKET_REFERENCE])
    return Decimal(str(getattr(preference, config["adjustment_field"], 0) or 0))


def price_preference_out(preference, *, configured=True, include_adjustments=True):
    display_durations = display_duration_values(preference)
    selected_duration = display_durations.get(
        preference.price_type,
        DISPLAY_DURATION_DEFAULT_MINUTES,
    )
    result = {
        "price_type": preference.price_type,
        "price_label": PRICE_TYPE_CONFIG[preference.price_type]["label"],
        "configured": bool(configured),
        "updated_at": preference.updated_at.isoformat() if configured and preference.updated_at else None,
        "display_duration_minutes": selected_duration,
        "display_durations_minutes": display_durations,
        "display_expires_at": (
            preference.display_expires_at.isoformat()
            if preference.price_type in TEMPORARY_PRICE_TYPES and preference.display_expires_at
            else None
        ),
        "temporary_price_active": preference.price_type in TEMPORARY_PRICE_TYPES,
    }
    if not include_adjustments:
        return result
    result.update({
        "adjustments": {
            price_type: float(preference_adjustment(preference, price_type))
            for price_type in PRICE_TYPE_CONFIG
        },
        "options": [
            {
                "value": price_type,
                "label": config["label"],
                "temporary": price_type in TEMPORARY_PRICE_TYPES,
            }
            for price_type, config in PRICE_TYPE_CONFIG.items()
        ],
        "minimum_adjustment": float(PERCENT_MIN),
        "maximum_adjustment": float(PERCENT_MAX),
        "minimum_display_duration_minutes": DISPLAY_DURATION_MIN_MINUTES,
        "maximum_display_duration_minutes": DISPLAY_DURATION_MAX_MINUTES,
    })
    return result


def product_display_price(product, preference):
    config = PRICE_TYPE_CONFIG.get(preference.price_type, PRICE_TYPE_CONFIG[MallPricePreference.PRICE_MARKET_REFERENCE])
    base_price = getattr(product, config["product_field"], None)
    source_label = config["label"]
    if base_price is None:
        base_price = getattr(product, "guide_price", None)
        source_label = "指导价"
    if base_price is None:
        return {
            "display_price": None,
            "display_price_label": source_label,
            "display_price_type": preference.price_type,
            "display_price_adjustment": float(preference_adjustment(preference)),
            "display_price_floor_applied": False,
        }

    adjustment = preference_adjustment(preference)
    adjusted = Decimal(base_price) * (Decimal("1") + adjustment / Decimal("100"))
    floor_price = getattr(product, "a1_price", None)
    floor_applied = floor_price is not None and adjusted < Decimal(floor_price)
    effective = max(adjusted, Decimal(floor_price)) if floor_price is not None else adjusted
    effective = effective.quantize(MONEY_PRECISION, rounding=ROUND_HALF_UP)
    # Zero and negative values are placeholders, not storefront prices.
    # Keep the metadata so callers can still explain which tier was selected,
    # but expose an absent display price to aggregation and sorting.
    display_price = float(effective) if effective > 0 else None
    return {
        "display_price": display_price,
        "display_price_label": source_label,
        "display_price_type": preference.price_type,
        "display_price_adjustment": float(adjustment),
        "display_price_floor_applied": floor_applied,
    }


def product_solution_price_override(product, preference, *, configured):
    config = PRICE_TYPE_CONFIG.get(preference.price_type, PRICE_TYPE_CONFIG[MallPricePreference.PRICE_MARKET_REFERENCE])
    if not configured or not config["solution_field"]:
        return None
    # The storefront may fall back to the guide price when a selected archive
    # tier is empty, but that fallback is display-only. In solution context an
    # empty business tier must retain the existing archive pricing behavior.
    if getattr(product, config["product_field"], None) is None:
        return None
    display = product_display_price(product, preference)
    if display["display_price"] is None:
        return None
    return {
        "field": config["solution_field"],
        "price": display["display_price"],
        "price_type": preference.price_type,
        "price_label": display["display_price_label"],
        "adjustment": display["display_price_adjustment"],
    }


def product_price_fields(product, preference, *, configured=False):
    result = product_display_price(product, preference)
    result["solution_price_override"] = product_solution_price_override(
        product,
        preference,
        configured=configured,
    )
    return result


def price_preference_sort_key(product, preference):
    display_price = product_display_price(product, preference)["display_price"]
    if display_price is None or Decimal(str(display_price)) <= 0:
        return None
    return Decimal(str(display_price))
