"""Whitelisted, paged suggestions for existing company-scoped list filters."""
import json

from django.db.models import F, Q, CharField
from django.db.models.functions import Cast

from .errors import DomainError
from .paged_reads import query_filters
from .querying import search_queryset


FIELDS = {
    "warehousecompany": {
        "code": ("id", "code", ("code", "name", "short_name")),
        "name": ("id", "name", ("code", "name", "short_name")),
        "status": ("status", "status", ("status",)),
    },
    "warehouse": {
        "code": ("id", "code", ("code", "name")),
        "name": ("id", "name", ("code", "name")),
    },
    "warehouselocation": {
        "code": ("code", "code", ("code",)),
        "name": ("name", "name", ("name",)),
        "warehouse": ("warehouse_id", "warehouse__name", ("warehouse__name",)),
        "status": ("status", "status", ("status",)),
    },
    "material": {
        "code": ("id", "code", ("code", "name", "specification")),
        "name": ("id", "name", ("code", "name", "specification")),
        "keyword": ("name", "name", ("code", "name", "specification")),
        "category": ("category", "category", ("category",)),
        "status": ("status", "status", ("status",)),
    },
    "inventorybalance": {
        "material": ("material_id", "material__name", ("material__code", "material__name", "material__specification")),
        "warehouse": ("warehouse_id", "warehouse__name", ("warehouse__name",)),
        "location": ("location_id", "location__code", ("location__code",)),
        "batch": ("lot__batch_no", "lot__batch_no", ("lot__batch_no",)),
        "category": ("material__category", "material__category", ("material__category",)),
        "status": ("status", "status", ("status",)),
    },
    "inventorycount": {
        "number": ("document_no", "document_no", ("document_no",)),
        "warehouse": ("warehouse_id", "warehouse__name", ("warehouse__name",)),
        "scope": ("scope_description", "scope_description", ("scope_description",)),
        "status": ("status", "status", ("status",)),
        "owner": ("owner_name", "owner_name", ("owner_name",)),
    },
    "transferorder": {
        "number": ("document_no", "document_no", ("document_no",)),
        "warehouse": ("from_warehouse_id", "from_warehouse__name", ("from_warehouse__name",)),
        "toWarehouse": ("to_warehouse_id", "to_warehouse__name", ("to_warehouse__name",)),
        "item": ("lines__material_name", "lines__material_name", ("lines__material_code", "lines__material_name", "lines__to_material_code", "lines__to_material_name")),
        "status": ("status", "status", ("status",)),
        "owner": ("owner_name", "owner_name", ("owner_name",)),
    },
    "purchasereturn": {
        "id": ("document_no", "document_no", ("document_no", "purchase_order__document_no", "original_inbound__document_no")),
        "party": ("purchase_order__supplier_name", "purchase_order__supplier_name", ("purchase_order__supplier_name",)),
        "material": ("lines__original_inbound_line__material_name", "lines__original_inbound_line__material_name", (
            "lines__original_inbound_line__material_code",
            "lines__original_inbound_line__material_name",
            "lines__original_inbound_line__specification",
            "lines__original_inbound_line__batch_no",
        )),
        "returnType": ("return_type", "return_type", ("return_type",)),
        "status": ("status", "status", ("status",)),
    },
}


def _fallback_fields(model):
    fields = {field.name for field in model._meta.fields}
    result = {}
    for key, aliases in {
        "id": ("document_no", "code", "task_no", "request_no"),
        "number": ("document_no", "code", "task_no", "request_no"),
        "name": ("name", "supplier_name", "customer_name", "party_name", "target_name"),
        "status": ("status",),
        "owner": ("owner_name", "buyer_name", "applicant_name"),
    }.items():
        path = next((candidate for candidate in aliases if candidate in fields), None)
        if path:
            result[key] = (path, path, (path,))
    return result


def list_candidates(queryset, params):
    from ..source_documents.selectors.admission import visible_sources
    queryset = visible_sources(queryset, params.get('direction'))
    field = params.get("candidateField", "")
    model_name = queryset.model._meta.model_name
    mapping = {**_fallback_fields(queryset.model), **FIELDS.get(model_name, {})}.get(field)
    if not mapping:
        raise DomainError("不支持的候选字段", code="INVALID_FILTER")

    value_path, label_path, search_paths = mapping
    filters = query_filters(params.get("filters"))
    filters.pop(field, None)
    safe = {key: value for key, value in params.items() if key not in {
        "candidateField", "q", "keyword", "page", "pageSize", "sort", "filters", "status",
    }}
    safe["filters"] = json.dumps(filters, ensure_ascii=False)
    query = search_queryset(queryset.all(), safe)
    if field == 'category' and model_name in ('material', 'inventorybalance'):
        from ..master_data.categories.tree import category_name
        query = query.annotate(category_display_name=category_name('material' if model_name == 'inventorybalance' else ''))
        value_path = label_path = 'category_display_name'
        search_paths = ('category_display_name',)
    if params.get("status") and field != "status":
        query = query.filter(status=params["status"])

    keyword = str(params.get("q", "")).strip()
    if model_name == "material" and field == "keyword":
        parts = [candidate_values(query, path, path, keyword) for path in search_paths]
        return paginate_candidates(parts[0].union(*parts[1:]), params)
    if keyword:
        condition = Q()
        for path in search_paths:
            condition |= Q(**{path + "__icontains": keyword})
        query = query.filter(condition)

    if model_name == 'transferorder' and field == 'item':
        source = candidate_values(query, 'lines__material_name', 'lines__material_name')
        target = candidate_values(query, 'lines__to_material_name', 'lines__to_material_name')
        return paginate_candidates(source.union(target), params)

    if str(params.get("freeText", "")).lower() in ("true", "1"):
        value_path = label_path
    return paginate_candidates(candidate_values(query, value_path, label_path), params)


def candidate_values(query, value_path, label_path, keyword=""):
    rows = query.order_by().annotate(
        value=Cast(F(value_path), CharField()),
        label=Cast(F(label_path), CharField()),
    ).values("value", "label").exclude(value__isnull=True).exclude(value="").distinct()
    return rows.filter(label__icontains=keyword) if keyword else rows


def paginate_candidates(rows, params):
    """Count/distinct/order in SQL; hydrate only the requested candidate page."""
    try:
        page = max(1, int(params.get("page", 1)))
        page_size = min(200, max(1, int(params.get("pageSize", 50))))
    except (TypeError, ValueError):
        raise DomainError("分页格式错误", code="INVALID_PAGINATION") from None
    total = rows.count()
    items = list(rows.order_by("label", "value")[(page - 1) * page_size:page * page_size])
    return {"ok": True, "items": items, "pagination": {
        "page": page, "pageSize": page_size, "total": total,
    }}
