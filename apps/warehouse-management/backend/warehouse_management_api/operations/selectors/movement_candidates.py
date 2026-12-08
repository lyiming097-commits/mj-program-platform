"""Distinct filter suggestions across the complete merged movement scope."""
from .movement_lists import list_identities
from .screenshot_fields import SNAPSHOT_NAMES, screenshot_path


FIELD_KEYS = {
    "id": "id", "source": "source", "party": "party", "owner": "owner",
    "material": "material", "item": "material", "code": "code", "name": "name", "spec": "spec",
    "warehouse": "warehouse", "location": "location", "unit": "unit",
    "search": "search", "taskNo": "taskNo",
    "quantity": "quantity",
}
FIELD_KEYS.update({name.split('_')[0]+''.join(part.title() for part in name.split('_')[1:]):name.split('_')[0]+''.join(part.title() for part in name.split('_')[1:]) for name in SNAPSHOT_NAMES})
FIELD_KEYS['warehouseReviewFlag']='warehouseReviewFlag'


def _params_without_own_filter(params, field):
    import json
    from ...application.paged_reads import query_filters
    scoped = dict(params)
    filters = query_filters(scoped.get("filters"))
    filters.pop(FIELD_KEYS.get(field), None)
    filters.pop(params.get('customField'),None)
    scoped["filters"] = json.dumps(filters, ensure_ascii=False)
    return scoped


def _paths(group, field):
    snapshot=screenshot_path(group,field)
    if snapshot is not None:
        return (snapshot[0],) if snapshot[0] else ()
    if field == "quantity":
        from ...source_documents.selectors.paged_progress import SPECS
        quantity = SPECS[group.progress][2] if group.progress else "actual_quantity" if group.resource == "inbound" else "quantity"
        return (group.lines + "__" + quantity,)
    if field == "search": return (group.number, group.party)
    if field == "taskNo": return ("task_no",) if group.progress in ("purchase", "production", "feeding") else ()
    if field in ("id", "source"):
        return (group.number,) if field == "id" or group.source_type == "" else (
            "source_display",) if "source_display" in {field.name for field in group.model._meta.fields} else (group.number,)
    if field == "party": return (group.party,)
    if field == "owner": return (group.owner,)
    if field == "warehouse":
        fields = {field.name for field in group.model._meta.fields}
        if "warehouse" in fields: return ("warehouse__name",)
        if "from_warehouse" in fields: return ("from_warehouse__name",)
        return ()
    if field == "location":
        return () if group.progress else (group.lines + ("__from_location__code" if group.source_type == "transfer" else "__location__code"),)
    line_paths = {
        "material": ("material_code", "material_name", "specification"),
        "item": ("material_code", "material_name", "specification"),
        "code": ("material_code",), "name": ("material_name",), "spec": ("specification",),
        "unit": ("unit",),
    }
    return tuple(group.lines + "__" + path for path in line_paths.get(field, ()))


def movement_candidates(params):
    from ...application.errors import DomainError

    field = params.get("candidateField", "")
    if field not in FIELD_KEYS:
        raise DomainError("不支持的出入库候选字段", code="INVALID_FILTER")
    scoped = _params_without_own_filter(params, field)
    identities, queries = list_identities(scoped, records=params.get("view") == "records")
    keyword = str(params.get("q", "")).strip().casefold()
    from ...application.list_candidates import candidate_values, paginate_candidates
    parts = []
    for group, query in queries.items():
        ids = [row["id"] for row in identities if row["group"] is group]
        if not ids: continue
        for path in _paths(group, field):
            parts.append(candidate_values(query.filter(pk__in=ids), path, path, keyword))
    if not parts:
        from ...source_documents.models import PurchaseOrder
        parts = [candidate_values(PurchaseOrder.objects.none(), "document_no", "document_no")]
    rows = parts[0].union(*parts[1:]) if len(parts) > 1 else parts[0]
    return paginate_candidates(rows, params)
