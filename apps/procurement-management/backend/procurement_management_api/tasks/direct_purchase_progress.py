"""Auxiliary progress uses purchase allocations and actual warehouse facts."""
from decimal import Decimal

from ..shared.reading import read_rows
from ..purchases.finished_allocations import finished_allocations

ZERO, ONE = Decimal(0), Decimal(1)


def product_facts(product):
    rows = read_rows(product, "direct_purchase_allocations", finished_allocations().filter(
        task_product=product).select_related(
            "order_line__order").prefetch_related("order_line__warehouse_feedbacks"))
    allocated = ordered = received = inspected = posted = returned = ZERO
    purchases = []
    for row in rows:
        line, order = row.order_line, row.order_line.order
        if order.status in {"cancelled", "merged"} or row.allocation_kind != "task" or row.disposition_id:
            continue
        allocated += row.quantity
        if order.status == "ordered":
            ordered += row.quantity
        weight = row.quantity / line.quantity if line.quantity else ZERO
        facts = [fact for fact in read_rows(line, "current_feedbacks", line.warehouse_feedbacks.all())
                 if fact.is_current and fact.kind == "purchase_receipt"]
        line_received = line_inspected = line_posted = line_returned = ZERO
        for fact in facts:
            snapshot = fact.source_snapshot or {}
            line_received += fact.received_quantity
            line_inspected += (min(fact.received_quantity, fact.inspected_quantity)
                               if fact.inspection_required else fact.received_quantity)
            line_posted += fact.qualified_quantity
            line_returned += Decimal(str(snapshot.get("returnedPostedQuantity", 0))) + Decimal(str(snapshot.get("returnedUnpostedQuantity", 0)))
        received += line_received * weight
        inspected += line_inspected * weight
        posted += line_posted * weight
        returned += line_returned * weight
        purchases.append({"purchaseId": str(order.pk), "number": order.number, "status": order.status,
            "lineId": str(line.pk), "quantity": str(row.quantity), "receivedQuantity": str(line_received * weight),
            "postedQuantity": str(line_posted * weight), "returnedQuantity": str(line_returned * weight)})
    ratio = lambda value: min(ONE, value / product.quantity) if product.quantity else ZERO
    return {"allocatedQuantity": allocated, "orderedQuantity": ordered, "receivedQuantity": received,
        "postedQuantity": posted, "returnedQuantity": returned, "remainingQuantity": max(ZERO, product.quantity - allocated),
        "inspectedQuantity": inspected, "purchaseRatio": ratio(ordered),
        "qualityRatio": ratio(inspected), "warehouseRatio": ratio(posted), "purchases": purchases}


def completion(product):
    facts = product_facts(product)
    issues = [row for row in read_rows(product, 'current_feedbacks',
        product.warehouse_feedbacks.filter(is_current=True)) if row.kind == 'finished_issue']
    shipped = sum((row.qualified_quantity for row in issues), ZERO)
    shipping = ONE if product.task.delivered_at else min(ONE, shipped/product.quantity) if product.quantity else ZERO
    return {"executionMode": "direct_purchase", "children": [], "preparations": {}, "assemblyTargets": {}, "actualKit": ZERO,
        "materialProgress": ZERO, "plannedKit": ZERO,
        "assembly": {"required": False, "requiredQuantity": ZERO, "skipped": True, "ratio": ZERO, "percent": 0},
        "directPurchase": facts, "ratios": {"purchase": ZERO, "assembly": ZERO,
            "quality": facts['qualityRatio'], "shipping": shipping, "warehouse": facts["warehouseRatio"]}}
