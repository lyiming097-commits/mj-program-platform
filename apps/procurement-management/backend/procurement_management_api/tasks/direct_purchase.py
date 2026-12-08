"""Create contract drafts and immutable demand allocations in one command."""
from decimal import Decimal
from django.db.models import Sum

from ..shared.errors import require
from ..shared.serializers import wire
from ..purchases.draft_services import save_purchase
from ..purchases.allocation_services import allocate
from .execution_modes import is_direct
from .models import TaskProduct
from .receipts import require_product_received
from .responsibility import product_purchaser


def create(ctx, task, data):
    ctx.require_business()
    require(task.execution_mode in {"direct_purchase", "mixed"}, "当前任务不采用辅料直接采购流程", code="EXECUTION_MODE_MISMATCH", status=409)
    products = {str(row.pk): row for row in TaskProduct.objects.select_for_update(no_key=True, of=("self",))
                .filter(task=task).select_related("item").order_by("pk")}
    lines, sources, buyer = [], [], None
    seen = set()
    for row in data["items"]:
        key = str(row["productId"])
        require(key in products and key not in seen, "采购明细不属于任务或重复")
        seen.add(key)
        product = products[key]
        require(is_direct(product), "辅料采购单仅接受直接采购明细", code="EXECUTION_MODE_MISMATCH", status=409)
        require_product_received(product)
        from ..purchases.material_policy import direct_buyer
        purchaser = direct_buyer(product.item_id, product_purchaser(ctx, product), ctx)
        ctx.require_business()
        require(buyer is None or buyer == purchaser, "同一采购单须使用同一采购负责人")
        buyer = purchaser
        require(product.item_id and product.item.enabled, "物料不存在或已停用")
        require(row["quantity"] <= product.quantity, "采购数量超过需求", code="DEMAND_EXCEEDED", status=409)
        from ..purchases.models import PurchaseAllocation
        used = PurchaseAllocation.objects.filter(task_product=product, disposition__isnull=True,
            allocation_kind="task").exclude(order__status__in=["cancelled", "merged"]).aggregate(v=Sum("quantity"))["v"] or Decimal(0)
        require(used + row["quantity"] <= product.quantity, "任务需求已被其他采购分配占用", code="DEMAND_EXCEEDED", status=409)
        lines.append({"itemId": product.item_id, "quantity": row["quantity"], "unitPrice": row["unitPrice"],
            "extraStockQuantity": Decimal(0), "requestedDueDate": row.get("requiredDate") or product.required_date,
            "note": row.get("note", "")})
        sources.append((product, row["quantity"]))
    order = save_purchase(ctx, {"ledgerId": task.ledger_id, "kind": "purchase", "purpose": "task",
        "buyerUserId": buyer, "supplierProfileId": data.get("supplierProfileId"),
        "approverUserId": data.get("approverUserId", ""), "requiredDate": data.get("requiredDate"),
        "header": {}, "note": data.get("note", ""), "lines": lines})
    allocate(ctx, order.pk, {"expectedVersion": order.row_version, "items": [
        {"orderLineId": line.pk, "taskId": task.pk, "taskProductId": product.pk,
         "quantity": quantity, "allocationKind": "task"}
        for line, (product, quantity) in zip(order.lines.order_by("line_no"), sources)]})
    return wire({"purchaseId": order.pk, "purchaseIds": [order.pk], "purchaseLineId": order.lines.order_by("line_no").first().pk})
