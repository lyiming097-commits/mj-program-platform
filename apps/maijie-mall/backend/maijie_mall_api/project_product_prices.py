"""Price completion on original project rows, with per-row conflict detection."""
import json
from decimal import Decimal, InvalidOperation

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import salted_hmac

from .api_utils import ApiError
from .solution_admin_prices import effective_unit_price

EDIT_MARKER = "_project_product_edit_revision"
PRICE_FIELDS = (
    ("quote_unit_price", "报价单价", "actual_factory_unit_price"),
    ("a1_unit_price", "A1 成本单价", "a1_unit_price"),
    ("a0_unit_price", "A0 单价", "a0_unit_price"),
    ("bom_unit_price", "BOM 单价", "bom_unit_price"),
)
PRICE_MODELS = {key: field for key, _, field in PRICE_FIELDS}


def price_values(item, *, admin=False):
    from .views_sales import _is_excel_import_item
    quote = item.actual_factory_unit_price
    quote_source = "方案填写"
    if quote is None and not _is_excel_import_item(item):
        quote = item.dealer_unit_price if item.dealer_unit_price is not None else item.unit_price
        quote_source = "原方案兼容价"
    values = {"quote_unit_price": quote, "a1_unit_price": item.a1_unit_price}
    sources = {"quote_unit_price": quote_source if quote is not None else "未填写",
               "a1_unit_price": "方案填写" if item.a1_unit_price is not None else "未填写"}
    if admin:
        for field in ("a0_unit_price", "bom_unit_price"):
            values[field] = effective_unit_price(item, field)
            sources[field] = ("未填写" if values[field] is None else "方案填写" if getattr(item, field) is not None
                              else "导入或档案价")
    from .price_lookup import source_label
    for field, value in values.items():
        label = source_label(item, field, value)
        if label:
            sources[field] = label
    return values, sources


def row_revision(item, solution):
    state = {
        "item": {field: getattr(item, field) for field in (
            "id", "updated_at", "product_id", "snapshot_json", "quantity", "remark", "classroom_type",
            "actual_factory_unit_price", "a1_unit_price", "a0_unit_price", "bom_unit_price",
            "unit_price", "dealer_unit_price",
        )},
        "solution": [solution.id, solution.repository_id, solution.version_no, solution.review_status,
                     solution.is_current, solution.classroom_configs, solution.opportunity.order_type],
        "effective_prices": price_values(item, admin=True)[0],
    }
    # A keyed digest cannot be used to guess a price hidden by field permissions.
    return salted_hmac("mall.project-product-row", json.dumps(state, cls=DjangoJSONEncoder,
                        sort_keys=True, separators=(",", ":"))).hexdigest()


def parse_number(value, label, *, quantity=False):
    if value in (None, "") and not quantity:
        return None
    try:
        if isinstance(value, bool) or len(str(value)) > 64:
            raise ValueError
        number = Decimal(str(value))
        precision = Decimal("0.001") if quantity else Decimal("0.01")
        maximum = Decimal("99999999999.999") if quantity else Decimal("9999999999.99")
        if not number.is_finite() or number < 0 or number > maximum or number != number.quantize(precision):
            raise ValueError
        return number.quantize(precision)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ApiError(f"{label}须为不小于 0 的数字，最多 {'3' if quantity else '2'} 位小数", 422, "INVALID_ROW_VALUE") from exc


def assert_product_rows_current(solution, rows):
    """Older full-editor drafts must not overwrite prices completed on source rows."""
    from django.db.models import Q
    from .models import SolutionItem
    # A draft based on an earlier version must also respect corrections on the
    # current version of the same repository. Current markers win by lineage.
    changed = SolutionItem.objects.filter(
        Q(solution=solution) | Q(solution__repository_id=solution.repository_id,
                                 solution__is_current=True, solution__is_deleted=False),
        snapshot_json__has_key=EDIT_MARKER,
    ).order_by("solution__is_current", "solution__version_no").values("id", "lineage_key", "snapshot_json")
    revisions = {}
    for item in changed:
        for identity in (str(item["id"]), str(item["lineage_key"])):
            revisions[identity] = item["snapshot_json"][EDIT_MARKER]
    for row in rows:
        if not isinstance(row, dict):
            continue
        current = revisions.get(str(row.get("lineage_key"))) or revisions.get(str(row.get("id")))
        if current and (row.get("snapshot_json") or {}).get(EDIT_MARKER) != current:
            raise ApiError("方案产品已在项目产品统计中更新，请重新加载最新方案后再保存；当前草稿未被覆盖。",
                           409, "PROJECT_PRODUCT_ROW_CHANGED")
