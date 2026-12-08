"""Ledger suggestions use the same complete, filtered scope as the ledger."""
import json

from django.db.models import CharField, F, Value
from django.db.models.functions import Cast, Concat

from ...application.errors import DomainError
from ...application.list_candidates import candidate_values, paginate_candidates
from ...application.paged_reads import query_filters
from .balances import balance_queryset, value_expression
from ..availability import available_expression


FIELDS = {
    "keyword": ("material__code", "material__name", "material__specification", "lot__batch_no", "location__code"),
    "code": ("material__code",), "name": ("material__name",), "spec": ("material__specification",),
    "warehouse": ("warehouse__name",), "location": ("location__code",),
    "warehouseCode": ("warehouse__code",), "planningTrackingNo": ("inventory_ledger_entries_balance_id__planning_tracking_no",),
    "warehouseLocation": ("warehouse__name", "location__code"),
    "batch": ("lot__batch_no",), "category": ("material__category",), "unit": ("material__unit",),
    "status": ("display_status",), "barcode": ("material_barcode", "batch_barcode", "lot__barcode"),
    "unitCost": ("lot__unit_cost",), "amount": ("amount_value",), "value": ("amount_value",),
    "last": ("last_movement_at",), "onHand": ("on_hand_quantity",),
    "locked": ("locked_quantity",), "available": ("available_value",),
    "locationId": (), "lotId": (),
}


def inventory_candidates(params, *, aging=False):
    field = params.get("candidateField", "")
    if field not in FIELDS:
        raise DomainError("不支持的库存候选字段", code="INVALID_FILTER")
    scoped = {key: value for key, value in params.items() if key not in {
        "candidateField", "resource", "q", "freeText", "page", "pageSize", "sort",
    }}
    config = query_filters(scoped.get("filters"))
    columns, custom = dict(config.get("columns", {})), dict(config.get("custom", {}))
    columns.pop(field, None)
    custom.pop(params.get("customField", field), None)
    scoped.pop("customField", None)
    scoped["filters"] = json.dumps({"columns": columns, "custom": custom}, ensure_ascii=False)
    # Ignore the field being suggested, while preserving every other criterion.
    if field in ("warehouse", "location", "batch", "category", "status", "keyword", "locationId", "lotId"):
        scoped.pop({"warehouse": "warehouseId", "location": "locationId", "locationId": "locationId", "lotId": "lotId"}.get(field, field), None)
    if aging:
        from .aging import aging_queryset
        mode = scoped.get('mode', 'all')
        if mode not in ('all', 'risk', 'fast', 'aged'):
            raise DomainError('库龄模式无效', code='INVALID_FILTER')
        query, _, _ = aging_queryset(scoped)
        if mode != 'all':
            query = query.filter(**{mode + '_flag': True})
    else:
        query = balance_queryset(scoped)
    if field == 'category':
        from ...master_data.categories.tree import category_name
        query = query.annotate(category_display_name=category_name('material'))
    if field in ("locationId", "lotId"):
        value_path = "location_id" if field == "locationId" else "lot_id"
        label = (
            Concat(F("warehouse__company__code"), Value(" · "), F("warehouse__name"), Value(" · "), F("location__code"))
            if field == "locationId"
            else Concat(F("warehouse__company__code"), Value(" · "), F("warehouse__name"), Value(" · "), F("lot__batch_no"))
        )
        rows = query.order_by().annotate(
            value=Cast(F(value_path), CharField()), label=label,
        ).values("value", "label").distinct()
        keyword = str(params.get("q", "")).strip()
        if keyword:
            rows = rows.filter(label__icontains=keyword)
        return paginate_candidates(rows, params)
    query = query.annotate(
        amount_value=value_expression(), available_value=available_expression(),
        material_barcode=Concat(Value("MAT-"), F("material__code")),
        batch_barcode=Concat(Value("LOT-"), F("lot__company__code"), Value("-"), F("material__code"), Value("-"), F("lot__batch_no")),
    )
    keyword = str(params.get("q", "")).strip()
    paths = ('category_display_name',) if field == 'category' else FIELDS[field]
    parts = [candidate_values(query, path, path, keyword) for path in paths]
    return paginate_candidates(parts[0].union(*parts[1:]) if len(parts) > 1 else parts[0], params)
