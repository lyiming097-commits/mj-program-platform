from decimal import Decimal
from ..shared.snapshot_models import ImportedSnapshot
from ..prototype_seed.common import SOURCE
from ..tasks.models import TaskProduct
from ..access.reserve_scope import products as visible_products
from .historical_catalog import STEPS


def reference_rows(ctx, params):
    marker = ImportedSnapshot.objects.filter(kind="prototype-seed", source_key=SOURCE + ":workshops", source_revision=1).first()
    if not marker or params.get("person"):
        return []
    products = {str(p.pk): p for p in visible_products(ctx, TaskProduct.objects.filter(row_version=1)).select_related("task")}
    result = []
    for row in marker.payload["rows"]:
        product = products.get(row["taskProductId"])
        if not product or product.production_allocations.exists():
            continue
        if params.get("ledgerId") and row["ledgerId"] != str(params["ledgerId"]):
            continue
        if params.get("workshop") and row["workshopId"] != params["workshop"]:
            continue
        if params.get("scope") and row["scope"] != params["scope"]:
            continue
        task = product.task
        due = product.required_date.isoformat() if product.required_date else None
        if params.get("date") and due != params["date"]:
            continue
        q = params.get("q", "").casefold()
        if q and q not in " ".join([task.number, task.title, row["productName"], row["partName"], row["partCode"]]).casefold():
            continue
        status = {"current_pending": "pending", "current_running": "running", "current_done": "done", "handoff_done": "handed_off"}[row["scope"]]
        part = row.get("part") or {}
        completed = part.get("completedQty")
        result.append({"id": row["id"], "version": "1", "ledgerId": row["ledgerId"], "procurementTaskId": str(task.pk), "workshopCode": row["workshopId"], "orderNumber": task.number, "orderName": task.title, "products": [{"id": str(product.pk), "name": product.item_name}], "itemName": row["partName"], "itemCode": row["partCode"], "unit": row["unit"], "quantity": str(row["quantity"]), "completedQuantity": str(completed) if completed is not None else None, "handedQuantity": None, "requiredDate": due, "status": status, "scope": row["scope"], "sourceStatus": row["status"], "scheduleState": "unknown", "estimatedFinish": None, "sequence": len(result), "cycle": 1, "reworkStart": 0, "operations": STEPS[row["workshopId"]], "operationTotals": [None] * len(STEPS[row["workshopId"]]), "reports": [], "handoffs": [], "attachments": [], "warehouseRequests": [], "readOnly": True, "authority": "prototype_external"})
    return result
