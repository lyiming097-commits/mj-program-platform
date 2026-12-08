"""Product and historical execution facts; manual technical flags never imply completion."""
from decimal import Decimal

from ..catalogs.models import Item
from ..purchases.models import PurchaseOrderLine
from ..purchases.finished_allocations import finished_allocations

ZERO, ONE = Decimal(0), Decimal(1)


def registrations(product, split_key):
    from ..shared.reading import read_rows
    return [row for row in read_rows(product, "preparation_registrations", product.preparation_registrations.all())
            if row.split_key == split_key]


def purchase_facts(product, split_key, action):
    """Only the current target's execution references contribute to its arrivals."""
    ids = {ref['lineId'] for row in registrations(product, split_key) if row.action == action
           for ref in row.execution_refs if ref.get('type') == 'purchase' and ref.get('lineId')}
    lines = PurchaseOrderLine.objects.filter(pk__in=ids).exclude(order__status='cancelled').select_related('order')
    if action in {'parts', 'production'}:
        from django.db.models import Q
        lines = PurchaseOrderLine.objects.filter(Q(pk__in=ids) | Q(allocations__pre_purchase__task_product=product, allocations__pre_purchase__split_key=split_key, allocations__pre_purchase__kind='outsource' if action == 'production' else 'purchase')).exclude(order__status__in=['cancelled', 'merged']).distinct().select_related('order').prefetch_related('allocations', 'warehouse_feedbacks')
    ordered, received, qualified, remaining = ZERO, ZERO, ZERO, ZERO
    arrived_complete, qualified_complete = bool(lines), bool(lines)
    records = []
    for line in lines:
        from ..purchases.source_quantities import assigned
        allocations = list(line.allocations.all())
        source = [row for row in allocations if row.task_product_id == product.pk and row.pre_purchase_id]
        own_quantity = sum((row.quantity for row in source), ZERO) if source else line.quantity
        own_received, own_qualified = assigned(line, 'received_quantity'), assigned(line)
        ordered += own_quantity
        line_received, line_qualified = ZERO, ZERO
        for fact in (row for row in line.warehouse_feedbacks.all() if row.is_current):
            receipt = sum((own_received.get(row.pk, ZERO) for row in source), ZERO) if source else fact.received_quantity
            accepted = sum((own_qualified.get(row.pk, ZERO) for row in source), ZERO) if source else fact.qualified_quantity
            received += receipt
            qualified += accepted
            line_received += receipt
            line_qualified += accepted
            snapshot = fact.source_snapshot or {}
            dates = sorted(str(doc.get('documentDate')) for doc in snapshot.get('documents', [])
                           if doc.get('active') is not False and doc.get('documentDate')
                           and Decimal(str(doc.get('receivedQuantity') or 0)) > ZERO)
            records.append({'id': str(fact.pk), 'number': line.order.number,
                            'receivedQuantity': str(receipt),
                            'qualifiedQuantity': str(accepted),
                            'date': dates[-1] if dates else fact.as_of.date().isoformat() if fact.as_of and fact.received_quantity else '',
                            'status': fact.status})
        arrived_complete = arrived_complete and line_received >= own_quantity
        qualified_complete = qualified_complete and line_qualified >= own_quantity
        remaining += max(ZERO, own_quantity-line_qualified)
    records.sort(key=lambda row: (row['date'], row['number']))
    return {'orderedQuantity': str(ordered), 'receivedQuantity': str(received),
            'qualifiedQuantity': str(qualified), 'remainingQuantity': str(remaining),
            'arrivedComplete': arrived_complete,
            'qualifiedComplete': qualified_complete,
            'actualDate': next((row['date'] for row in reversed(records) if row['date']), ''),
            'records': records}


def purchase_history(task, ctx):
    """Hints use completed commercial orders in the caller's visible ledger."""
    if not ctx.can_use_business:
        return []
    from django.db.models import F
    from ..access.permissions import visible_purchases
    rows = PurchaseOrderLine.objects.filter(
        order__in=visible_purchases(ctx).filter(ledger_id=task.ledger_id, status__in=['approved', 'ordered']),
        order__supplier_profile__isnull=False,
    ).select_related('order__supplier_profile__supplier').order_by(
        F('order__ordered_at').desc(nulls_last=True), '-order__created_at', '-created_at')
    result, seen = [], set()
    for line in rows:
        if not line.item_code:
            continue
        key = (line.item_code, line.unit)
        if key in seen:
            continue
        seen.add(key)
        result.append({'code': line.item_code, 'unit': line.unit,
                       'supplierProfileId': str(line.order.supplier_profile_id),
                       'supplierName': line.order.supplier_profile.supplier.name,
                       'unitPrice': str(line.unit_price), 'orderNumber': line.order.number})
    return result


def preparation_ratio(product, split_key="", quantity=None):
    return preparation_summary(product, split_key, quantity)['kitRatio']


def preparation_summary(product, split_key="", quantity=None):
    total = quantity if quantity is not None else product.quantity
    rows = registrations(product, split_key)
    from ..warehouse_sync.reservations.projection import stock_plan
    inventory = stock_plan(product, split_key, rows)
    stock = inventory['planned']
    finished = sum((row.quantity for row in rows if row.action == "finished"), ZERO)
    # Legacy product-level receipts cannot be attributed to every split item.
    from ..shared.reading import read_rows
    receipts = [row for row in read_rows(product, "current_feedbacks", product.warehouse_feedbacks.filter(is_current=True))
                if row.kind == "finished_receipt"]
    if split_key:
        receipts = [row for row in receipts if (row.source_snapshot or {}).get("splitKey") == split_key]
    received = sum((row.qualified_quantity for row in receipts), ZERO)
    if split_key:
        from ..warehouse.finished_inbounds.projection import split_received
        received += split_received(product, split_key)
    order_ids = {ref["id"] for row in rows for ref in row.execution_refs if ref.get("type") == "purchase"}
    allocations = list(read_rows(product, "direct_purchase_allocations",
        finished_allocations().filter(task_product=product).select_related("order_line")))
    if split_key:
        allocations = [row for row in allocations if str(row.order_id) in order_ids]
    direct = ZERO
    for allocation in allocations:
        line = allocation.order_line
        arrived = sum((row.qualified_quantity for row in read_rows(line, "current_feedbacks", line.warehouse_feedbacks.filter(is_current=True))), ZERO)
        direct += min(allocation.quantity, arrived * allocation.quantity / line.quantity)
    accepted_stock = min(stock, inventory['ready'] + min(inventory['legacyQuantity'], max(ZERO, received-direct)))
    remaining = max(ZERO, total-stock-finished)
    from .preparation_materials import material_capacities
    kit, progress, planned_kit = material_capacities(product, split_key, remaining)
    return {'kitRatio': min(ONE, (accepted_stock+direct+kit)/total) if total else ZERO,
            'progressRatio': min(ONE, (accepted_stock+direct+progress)/total) if total else ZERO,
            'plannedKitRatio': min(ONE, (accepted_stock+direct+planned_kit)/total) if total else ZERO}


def target_capabilities(product, split_key="", total=None, item=None, *, target=None, rows=None, stock=None):
    total = total if total is not None else product.quantity
    rows = registrations(product, split_key) if rows is None else rows
    if stock is None:
        from ..warehouse_sync.reservations.projection import stock_plan
        stock = stock_plan(product, split_key, rows)['planned']
    finished = sum((row.quantity for row in rows if row.action == "finished"), ZERO)
    material = max((row.quantity for row in rows if row.action in {"parts", "production"}), default=ZERO)
    supply = execution_supply(target, item) if target else product.supply
    own = supply == "make"
    run = product.bom_runs.filter(split_key=split_key).order_by("-run_no").first()
    has_production = not run or run.lines.filter(source_type__in=["make", "outsource"]).exists()
    history = {row.action for row in rows}
    reasons = {
        "stock": "已安排采购或生产，不能重复调用库存" if finished or material else "",
        "finished": "自有产品通过零部件采购与车间生产备料" if own else "",
        "parts": "外购成品无需零部件采购" if not own else "",
        "production": "外购成品无需车间生产" if not own else "BOM 未配置车间生产零部件" if not has_production else "",
    }
    if stock >= total:
        for action in ["finished", "parts", "production"]:
            reasons[action] = "库存调用已覆盖全部数量"
    return {"supply": supply, "remainingQuantity": str(max(ZERO,total-stock-finished)),
            "actions": {action: {"enabled": not reason or action in history, "reason": reason,
                                 "hasRecords": action in history} for action, reason in reasons.items()}}


def execution_item(target):
    if not target.split_key:
        return target.task_product.item
    if not target.item_code:
        return None
    return Item.objects.filter(code=target.item_code, unit=target.unit, enabled=True).first()


def execution_supply(target, item=None):
    """Read supply identity for existing execution targets; never creates targets."""
    if not target.split_key:
        return target.task_product.supply
    category = (target.source_snapshot or {}).get("category")
    if category in {"finished", "external"}:
        return "buy"
    if category in {"module", "part"}:
        return "make"
    return item.default_supply if item else target.task_product.supply
