"""The only composition boundary for procurement policy."""
from copy import deepcopy
from contextvars import ContextVar
from contextlib import contextmanager

from .defaults import default_data
from .models import GlobalProcurementSettings
from .assignment_categories import category_needs_purchaser, non_purchasing_category_keys


def merge_data(base, changes):
    result = deepcopy(base)
    for key, value in changes.items():
        if key == "categoryPurchasers" and isinstance(value, list) and value and all(
            isinstance(row, dict) and row.get("categoryId") is not None and row.get("level") is not None
            for row in value
        ):
            by_category = {
                (str(row.get("level")), str(row.get("categoryId"))): deepcopy(row)
                for row in result.get(key, [])
                if isinstance(row, dict)
            }
            by_category.update({
                (str(row.get("level")), str(row.get("categoryId"))): deepcopy(row)
                for row in value
            })
            result[key] = list(by_category.values())
        elif isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_data(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def resolve(ledger_id=None):
    """Return the single public procurement configuration.

    ``ledger_id`` remains accepted because business callers pass their current
    ledger as part of the normal policy lookup. It intentionally has no effect:
    procurement settings are global and there are no ledger overrides.
    """
    common = GlobalProcurementSettings.objects.filter(key="global").first()
    shape = default_data()
    stored = {key: deepcopy(value) for key, value in (common.data if common else {}).items() if key in shape}
    if isinstance(stored.get("options"), dict):
        stored["options"] = {key: value for key, value in stored["options"].items() if key in shape["options"]}
    # Retired settings never become active again, including before migration.
    if isinstance(stored.get("productRules"), dict):
        stored["productRules"].pop("seriesPurchasers", None)
        rules = stored["productRules"].get("categoryPurchasers", [])
        if rules:
            excluded = non_purchasing_category_keys()
            stored["productRules"]["categoryPurchasers"] = [
                row for row in rules
                if (int(row["level"]), int(row["categoryId"])) not in excluded
            ]
    data = merge_data(default_data(), stored)
    return {"data": data, "globalVersion": str(common.row_version if common else 0)}


_read_cache = ContextVar("procurement_settings_request_cache", default=None)


@contextmanager
def settings_read_scope():
    token = _read_cache.set({})
    try:
        yield
    finally:
        _read_cache.reset(token)


def invalidate_read_cache():
    cache = _read_cache.get()
    if cache is not None:
        cache.clear()


def effective_data(ledger_id=None):
    cache, key = _read_cache.get(), "global"
    if cache is None:
        return resolve(ledger_id)["data"]
    if key not in cache:
        cache[key] = resolve(ledger_id)["data"]
    return cache[key]


def purchaser_for(ledger_id, series_id):
    """Resolve only category rules, from the third level to the first."""
    path = _series_category_path(series_id)
    if not category_needs_purchaser(path):
        return ""
    data = effective_data(ledger_id)
    product_rules = data.get("productRules") or {}
    category_rules = {
        (int(row["level"]), str(row["categoryId"])): row["userId"]
        for row in product_rules.get("categoryPurchasers", [])
        if isinstance(row, dict) and str(row.get("level", "")).isdigit()
        and row.get("categoryId") is not None and row.get("userId")
    }
    for part in reversed(path):
        key = (int(part["level"]), str(part["id"]))
        if key in category_rules:
            return category_rules[key]
    return ""


def _series_category_path(series_id):
    from ..product_sync.models import ProductSyncBinding

    binding = ProductSyncBinding.objects.filter(
        catalog_product__series_id=series_id,
        status__in=["ready", "deleted"],
    ).order_by("-observed_at", "-source_product_id").first()
    path = binding.source_snapshot.get("categoryPath") if binding else None
    if isinstance(path, list):
        parts = [part for part in path if isinstance(part, dict) and part.get("level") in (1, 2, 3)
                 and type(part.get("id")) is int]
        if parts:
            return parts
    # A deletion envelope may omit the path; the bound leaf ID is still exact.
    from ..catalogs.models import ProductSeries
    series = ProductSeries.objects.filter(pk=series_id, source_category_level=3).first()
    return [{"id": series.source_category_id, "level": 3}] if series and series.source_category_id else []
