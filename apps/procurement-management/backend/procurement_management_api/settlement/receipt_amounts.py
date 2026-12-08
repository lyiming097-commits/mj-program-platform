from ..shared.money import precise
"""Auxiliary payability follows actual warehouse posting, including returns."""
from decimal import Decimal
from ..shared.money import money


@precise
def auxiliary_received_amount(order, *, legacy_amount=Decimal(0)):
    if order.purpose != "task" or not order.allocations.filter(task_product__execution_mode="direct_purchase").exists():
        return None
    total = direct_value = nominal = Decimal(0)
    for line in order.lines.prefetch_related("warehouse_feedbacks", "allocations__task_product"):
        direct = sum((row.quantity for row in line.allocations.all()
                      if row.allocation_kind == "task" and row.task_product.execution_mode == "direct_purchase"), Decimal(0))
        direct = min(line.quantity, direct)
        posted = sum((fact.qualified_quantity for fact in line.warehouse_feedbacks.all()
                      if fact.is_current and fact.kind == "purchase_receipt"), Decimal(0))
        total += min(direct, max(Decimal(0), posted) * direct / line.quantity) * line.line_amount / line.quantity
        direct_value += direct * line.line_amount / line.quantity
        nominal += line.line_amount
    return money(total + legacy_amount * (nominal-direct_value) / nominal) if nominal else money(0)
