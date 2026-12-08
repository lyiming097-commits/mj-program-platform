"""Finished supply is identified by its allocation, not just the merged line.

Pre-purchase lines can combine multiple BOM sources and leave the line's
disposition empty. Their source lives on each allocation; none of those
quantities, including extra stock, can replace finished-product demand.
"""
from .models import PurchaseAllocation


def finished_allocations():
    return PurchaseAllocation.objects.filter(
        disposition__isnull=True,
        pre_purchase__isnull=True,
        order_line__disposition__isnull=True,
        allocation_kind='task',
        order__kind='purchase',
    ).exclude(order__status__in=['cancelled', 'merged'])
