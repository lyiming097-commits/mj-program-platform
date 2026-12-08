"""One deterministic assignment for display, kit calculation and source details."""
from datetime import date, datetime, timezone
from decimal import Decimal
from ..shared.reading import read_rows

ZERO = Decimal(0)


def assigned(line, field='qualified_quantity'):
    allocations = list(line.allocations.all())
    quantity = min(line.quantity, max(ZERO, sum((getattr(row, field) for row in
        read_rows(line, 'current_feedbacks', line.warehouse_feedbacks.all()) if row.is_current), ZERO)))
    result = {}
    if not any(row.pre_purchase_id for row in allocations):
        # Preserve established direct/legacy allocation behavior.
        return {row.pk: min(row.quantity, quantity*row.quantity/line.quantity) for row in allocations}
    allocations.sort(key=lambda row: (row.allocation_kind != 'task', row.source_required_date or date.max,
        row.source_registered_at or datetime.max.replace(tzinfo=timezone.utc), str(row.pre_purchase_id or row.pk)))
    for row in allocations:
        result[row.pk] = min(quantity, row.quantity)
        quantity -= result[row.pk]
    return result


def disposition_lines(disposition):
    lines = {row.pk: row for row in disposition.purchase_lines.all()}
    for allocation in disposition.purchaseallocation_set.all():
        if allocation.pre_purchase_id:
            lines[allocation.order_line_id] = allocation.order_line
    return list(lines.values())


SOURCE_PREFETCH = (
    'pre_purchases', 'purchaseallocation_set__order_line__order',
    'purchaseallocation_set__order_line__allocations', 'purchaseallocation_set__order_line__warehouse_feedbacks',
)
