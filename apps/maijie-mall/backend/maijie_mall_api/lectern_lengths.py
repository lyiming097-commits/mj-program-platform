"""Validate only archive-backed lectern length selections, without rewriting snapshots."""
from collections import defaultdict

from .api_utils import ApiError
from .category_utils import clean_category_name
from .models import Product
from .product_source import ProductSourceError, request_product_detail


UNSUPPORTED_MESSAGE = "不支持此长度，易造成整体比例失衡，影响外观效果"
UNAVAILABLE_MESSAGE = "暂时无法确认讲台支持的长度，请重试"


def _snapshot(row):
    value = row.get("snapshot_json")
    return value if isinstance(value, dict) else {}


def _groups(row):
    value = _snapshot(row).get("option_selection")
    return [group for group in value if isinstance(group, dict)] if isinstance(value, list) else []


def _positive_id(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _source_id(row):
    # An actual product FK is authoritative; custom rows without an FK retain
    # the original mall product ID in their existing customization snapshot.
    return _positive_id(row.get("product_id")) or _positive_id(_snapshot(row).get("custom_option_source_product_id"))


def _identities(row):
    return [(key, str(row[key])) for key in ("id", "lineage_key") if row.get(key) not in (None, "")]


def _unchanged_length(row, previous):
    if _source_id(row) != _source_id(previous):
        return False
    if _snapshot(row).get("custom_option_source_product_id") != _snapshot(previous).get("custom_option_source_product_id"):
        return False
    old = _groups(previous)
    length_keys = {str(group.get("key")) for group in old if str(group.get("label", "")).strip() == "长度"}
    if not length_keys:
        return False
    # Use the stored field keys, not the incoming labels. Include product style
    # so switching the concrete product cannot masquerade as a quantity edit.
    keys = length_keys | {"commodity-style"}
    def selected(groups):
        return {str(group.get("key")): group.get("selected") for group in groups if str(group.get("key")) in keys}
    return selected(_groups(row)) == selected(old)


def _is_lectern(product):
    category = product.category
    while category is not None:
        if clean_category_name(category.name) == "讲台系列产品":
            return True
        category = category.parent
    return False


def _unavailable():
    raise ApiError(UNAVAILABLE_MESSAGE, 503, "LECTERN_LENGTH_UNAVAILABLE")


def validate_lectern_lengths(rows, previous_rows=()):
    """Check new/changed mall selections; historical edits use persisted identities.

    Call before any writes, after ordinary access/revision checks. Plain/manual
    and imported rows without mall selections retain their existing contracts.
    The caller must supply only server-loaded rows from the accessible object.
    """
    previous_by_id = defaultdict(list)
    for row in previous_rows:
        if isinstance(row, dict):
            for identity in _identities(row):
                previous_by_id[identity].append(row)
    candidates = []
    for row in rows:
        if not isinstance(row, dict) or not (_groups(row) or _snapshot(row).get("custom_option_product")):
            continue
        previous = [old for identity in _identities(row) for old in previous_by_id[identity]]
        if any(_unchanged_length(row, old) for old in previous):
            continue
        if _source_id(row):
            candidates.append(row)
    if not candidates:
        return

    sources = {product.pk: product for product in Product.objects.filter(
        pk__in={_source_id(row) for row in candidates},
    ).select_related("category__parent__parent__parent")}
    candidates = [row for row in candidates if _source_id(row) in sources and _is_lectern(sources[_source_id(row)])]
    if not candidates:
        return
    commodity_ids = set()
    for row in candidates:
        if sources[_source_id(row)].is_deleted:
            _unavailable()
        info = sources[_source_id(row)].commodity_info
        if isinstance(info, dict) and info.get("id"):
            commodity_ids.add(info["id"])
    members = defaultdict(list)
    for product in Product.objects.filter(is_deleted=False, commodity_info__id__in=commodity_ids).only("commodity_info"):
        info = product.commodity_info
        members[str(info["id"])].append(info.get("commodityValues") or {})

    details = {}
    for row in candidates:
        source = sources[_source_id(row)]
        info = source.commodity_info if isinstance(source.commodity_info, dict) else {}
        # Local products without archive commodity options keep their workflow.
        if not info.get("id") and not source.product_archive_id:
            continue
        if not source.product_archive_id:
            _unavailable()
        if source.product_archive_id not in details:
            try:
                details[source.product_archive_id] = request_product_detail(
                    source.product_archive_id,
                    cache_version=source.archive_updated_at.isoformat() if source.archive_updated_at else "",
                )
            except ProductSourceError:
                _unavailable()
        detail = details[source.product_archive_id]
        fields = detail.get("commodityFields") if isinstance(detail, dict) else None
        if not isinstance(fields, list):
            _unavailable()
        field = next((field for field in fields if isinstance(field, dict)
                      and field.get("enabled") is not False
                      and str(field.get("label") or field.get("name") or "").strip() == "长度"), None)
        if field is None:
            continue
        key = str(field.get("key") or "")
        selection = next((group.get("selected") for group in _groups(row) if str(group.get("key")) == key), None)
        options = field.get("options")
        if not key or not isinstance(options, list):
            _unavailable()
        enabled = {str(option.get("key")) for option in options if isinstance(option, dict) and option.get("enabled") is not False}
        if not isinstance(selection, str) or selection not in enabled:
            raise ApiError("请选择支持的讲台长度", 422, "LECTERN_LENGTH_UNSUPPORTED")
        values = members.get(str(info.get("id")), [])
        if any(isinstance(value, dict) and str(value.get(key) or "") == selection for value in values):
            continue
        if not values or any(not isinstance(value, dict) or not str(value.get(key) or "").strip() for value in values):
            _unavailable()
        raise ApiError(UNSUPPORTED_MESSAGE, 422, "LECTERN_LENGTH_UNSUPPORTED")
