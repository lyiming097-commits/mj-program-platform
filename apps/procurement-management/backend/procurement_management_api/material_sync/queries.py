"""Read-only binding resolution; safe for catalog GETs and locked BOM commits."""

from django.db import connection
from .models import MaterialSyncBinding, MaterialSyncState


def resolve_materials(rows, *, lock=False):
    ids = {int(row["materialId"]) for row in rows if str(row.get("materialId") or "").isdigit()}
    bindings = MaterialSyncBinding.objects.filter(pk__in=ids).order_by("source_material_id")
    if lock and connection.in_atomic_block:
        bindings = bindings.select_for_update()
    bindings = {value.pk: value for value in bindings}
    # Keep item locks in a stable order while committing business snapshots.
    from ..catalogs.models import Item
    items = Item.objects.filter(pk__in=[value.item_id for value in bindings.values() if value.item_id]).order_by("id")
    if lock and connection.in_atomic_block:
        items = items.select_for_update(no_key=True)
    items = {value.pk: value for value in items}
    resolved, issues = [], []
    for row in rows:
        material_id = int(row["materialId"]) if str(row.get("materialId") or "").isdigit() else None
        binding = bindings.get(material_id)
        item = items.get(binding.item_id) if binding else None
        code = str(row.get("materialCode", row.get("itemCode", ""))).strip()
        unit = str(row.get("unit") or "").strip()
        problem = None
        if not material_id:
            problem = ("MISSING_SOURCE_MATERIAL_ID", "BOM 缺少来源物料 ID，请在产品档案核对")
        elif binding is None:
            problem = ("MATERIAL_SYNC_PENDING", f"物料 {code} / {unit} 等待自动同步")
        elif binding.status == "blocked":
            problem = (binding.error_code, binding.error_message)
        elif binding.status == "disabled" or item is None or not item.enabled:
            problem = ("SOURCE_MATERIAL_DISABLED", f"来源物料 {code} 已废弃或停用，不能确认拆料")
        elif (item.code, item.unit) != (code, unit):
            problem = ("BOM_MATERIAL_IDENTITY_CHANGED", f"BOM 中的 {code} / {unit} 与当前物料身份不同，请重新获取 BOM")
        if problem:
            issues.append({"code": problem[0], "message": problem[1], "sourceNodeId": row.get("sourceNodeId"), "lineNo": row.get("lineNo"), "sourceMaterialId": material_id})
        resolved.append(None if problem else item)
    state = MaterialSyncState.objects.filter(pk="product-archive").first()
    status = "blocked" if any(value["code"] != "MATERIAL_SYNC_PENDING" for value in issues) else "pending" if issues else "ready"
    if status == "pending" and state and state.last_error:
        status = "unavailable"
    return resolved, issues, {
        "status": status,
        "lastSyncedAt": state.last_success_at.isoformat() if state and state.last_success_at else None,
        "message": state.last_error if status == "unavailable" else "",
        "issues": issues,
    }
