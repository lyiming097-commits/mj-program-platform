"""Distribute saved line amounts, including legacy rounded contracts, exactly once."""
from collections import defaultdict
from decimal import Decimal
from ..shared.money import allocate, money, precise


@precise
def source_amounts(order, allocations=None):
    rows = list(allocations if allocations is not None else order.allocations.select_related('order_line').order_by('id'))
    groups = defaultdict(list)
    for row in rows:
        groups[row.order_line_id].append(row)
    result = {}
    for entries in groups.values():
        entries.sort(key=lambda row: str(row.pk))
        line = entries[0].order_line
        weights = [(str(row.pk), row.quantity) for row in entries]
        remainder = line.quantity - sum((row.quantity for row in entries), Decimal(0))
        if remainder > 0:
            weights.append(('unallocated', remainder))
        if any(value > 0 for _, value in weights):
            result.update(allocate(line.line_amount, weights))
        else:
            result.update({str(row.pk): money(0) for row in entries})
    return result
