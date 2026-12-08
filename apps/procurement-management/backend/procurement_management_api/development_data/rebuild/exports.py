"""Versioned hand-off manifest; warehouse writes stay in its own command."""

from ...purchases.models import PurchaseOrder
from ...production.models import ProductionLine
from .catalog import catalog
from .cases import task
from .common import DATASET, state


def export():
    meta = state("catalog").payload
    cat = catalog()
    result = {**meta, "orders": [], "production": [], "finished": [], "cases": {}}
    for case in ("intake", "bom", "execution", "closeout"):
        obj = task(case)
        product = obj.products.get()
        result["cases"][case] = {
            "taskId": str(obj.pk),
            "taskNumber": obj.number,
            "productId": str(product.pk),
            "url": f"/procurement-management/?ledgerId={obj.ledger_id}&view=workflow&task={obj.pk}",
        }
        if case not in ("execution", "closeout"):
            continue
        orders = (
            PurchaseOrder.objects.filter(allocations__task=obj)
            .distinct()
            .order_by("pk")
        )
        for order in orders:
            line = order.lines.get()
            result["orders"].append(
                {
                    "id": str(order.pk),
                    "lineId": str(line.pk),
                    "itemId": str(line.item_id),
                    "quantity": str(line.quantity),
                    "case": case,
                }
            )
        for line in ProductionLine.objects.filter(order__task=obj):
            result["production"].append(
                {
                    "id": str(line.pk),
                    "orderId": str(line.order_id),
                    "itemId": str(line.item_id),
                    "quantity": str(line.quantity),
                    "case": case,
                    "completedQuantity": str(line.completed_quantity),
                }
            )
        if case == "closeout":
            result["finished"].append(
                {
                    "id": str(product.pk),
                    "taskId": str(obj.pk),
                    "itemId": str(product.item_id),
                    "quantity": str(product.quantity),
                    "case": case,
                }
            )
    return result
