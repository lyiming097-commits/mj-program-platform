"""Quantities belonging to one demand, independent of contract receipt stages."""
from decimal import Decimal

from ..shared.reading import read_rows

ZERO = Decimal(0)


def receipt_stock_overlap(committed, stock, received, demand):
    """Holds above the demand's uncontracted quota fulfil its existing receipts."""
    return min(stock, received, max(ZERO, committed+stock-demand))


def purchase_supply(disposition, product_id, *, with_evidence=False, direct_only=False):
    committed, extra, received, ordered = ZERO, ZERO, ZERO, ZERO
    evidence = []
    from ..purchases.source_quantities import disposition_lines, assigned
    for line in disposition_lines(disposition):
        if direct_only and line.order.document_origin == "pre_purchase":
            continue
        all_allocations = list(line.allocations.all())
        allocations = [row for row in all_allocations
            if row.task_product_id == product_id and row.disposition_id == disposition.pk]
        task_quantity = (sum((row.quantity for row in allocations if row.allocation_kind == 'task'), ZERO)
            if all_allocations else min(disposition.quantity, max(ZERO, line.quantity-line.extra_stock_quantity)))
        extra_quantity = (sum((row.quantity for row in allocations if row.allocation_kind == 'extra_stock'), ZERO)
            if all_allocations else line.extra_stock_quantity)
        feedback = [row for row in read_rows(line, 'current_feedbacks', line.warehouse_feedbacks.all()) if row.is_current]
        arrived = max(ZERO, sum((row.qualified_quantity for row in feedback), ZERO))
        allocation_receipts = assigned(line)
        task_received = (sum((allocation_receipts.get(row.pk, ZERO) for row in allocations if row.allocation_kind == 'task'), ZERO) if all_allocations else min(task_quantity, arrived))
        if line.order.status == 'merged':
            continue
        if line.order.status == 'cancelled' and disposition.action != 'outsource':
            continue
        # Cancelling work frees only its unfulfilled quota. Receiving a live
        # contract fulfils the commitment instead of creating another supply.
        committed += task_received if line.order.status == 'cancelled' else task_quantity
        extra += min(extra_quantity, max(ZERO, arrived-task_quantity)) if line.order.status == 'cancelled' else extra_quantity
        received += task_received
        if line.order.status == 'ordered':
            ordered += task_quantity
        if with_evidence:
            evidence.append((str(line.pk), str(line.order_id), line.order.status,
                str(line.order.row_version), str(task_quantity), str(extra_quantity),
                tuple((str(row.pk), row.source_revision, str(row.qualified_quantity)) for row in feedback)))
    return {'committed': committed, 'extra': extra, 'received': received, 'ordered': ordered}, evidence


def reservation_quantity(disposition, owner):
    if owner:
        facts = owner.facts
        consumed = max(ZERO, Decimal(facts.get('consumedQuantity', '0')))
        return max(consumed, Decimal(facts.get('requestedQuantity', '0'))-Decimal(facts.get('releasedQuantity', '0'))
            if owner.status == 'active' else ZERO)
    return sum((row.quantity for row in disposition.reservations.all()
        if row.status in {'planned', 'consumed'}), ZERO)


def historical_quantity(disposition, owner=None):
    """Do not revive cancelled execution; retain unlinked legacy plans for review."""
    if disposition.action in {'purchase', 'outsource'}:
        pending = [row for row in disposition.pre_purchases.all() if row.status == 'active']
        if pending:
            legacy = purchase_supply(disposition, disposition.bom_run_line.run.task_product_id, direct_only=True)[0]["committed"] if disposition.action == "outsource" else ZERO
            return legacy + sum((row.task_quantity for row in pending), ZERO)
        from ..purchases.source_quantities import disposition_lines
        if disposition_lines(disposition):
            return purchase_supply(disposition, disposition.bom_run_line.run.task_product_id)[0]['committed']
    elif disposition.action == 'reserve':
        if owner or list(disposition.reservations.all()):
            return reservation_quantity(disposition, owner)
    elif disposition.action == 'production':
        orders = list(disposition.production_drafts.all())
        if orders:
            return min(disposition.quantity, sum((sum((line.quantity for line in order.lines.all()), ZERO)
                for order in orders if order.status != 'cancelled'), ZERO))
    elif disposition.action == 'transfer':
        plans = list(disposition.transfers.all())
        if plans:
            return sum((row.quantity for row in plans if row.status != 'cancelled'), ZERO)
    return disposition.quantity
