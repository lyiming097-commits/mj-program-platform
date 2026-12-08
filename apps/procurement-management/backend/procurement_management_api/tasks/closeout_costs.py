from ..shared.money import precise
"""Attribute shared orders and auxiliary expenses to the current task once."""
from decimal import Decimal, ROUND_HALF_UP

ZERO, CENT = Decimal(0), Decimal("0.000001")


@precise
def order_share(task, order):
    from ..purchases.source_amounts import source_amounts
    allocations = list(order.allocations.select_related('order_line').order_by('id'))
    amounts = source_amounts(order, allocations)
    allocated = sum((amounts[str(row.pk)] for row in allocations if row.task_id == task.pk), ZERO)
    total = sum((line.line_amount for line in order.lines.all()), ZERO)
    if total:
        return min(Decimal(1), allocated/total)
    quantity = sum((line.quantity for line in order.lines.all()), ZERO)
    return min(Decimal(1), sum((row.quantity for row in order.allocations.filter(task=task)), ZERO)/quantity) if quantity else ZERO


@precise
def expense_share(task, expense, orders):
    benefits = list(expense.beneficiaries.all())
    if benefits:
        current = next((version for version in expense.cost_versions.all() if version.version == expense.cost_version), None)
        if current:
            amount = sum((line.amount for line in current.lines.all() if line.task_product.task_id == task.pk), ZERO)
            return amount / expense.amount if expense.amount else ZERO
        # This is business attribution only; pending costs are never booked.
        return Decimal(sum(row.task_product.task_id == task.pk for row in benefits)) / len(benefits)
    shares = {row.pk: order_share(task,row) for row in orders}
    amount = sum((row.amount if row.task_id == task.pk else row.amount * shares.get(row.purchase_order_id,ZERO)
                  for row in expense.allocations.all()), ZERO)
    return min(Decimal(1), amount/expense.amount) if expense.amount else ZERO


@precise
def expense_cost(task, expense, orders):
    if not expense.include_in_cost:
        return ZERO
    current = next((version for version in expense.cost_versions.all() if version.version == expense.cost_version), None)
    if current:
        return sum((line.amount for line in current.lines.all() if line.task_product.task_id == task.pk), ZERO)
    if expense.beneficiaries.all():
        return ZERO
    # Legacy allocations retain their existing accounting meaning.
    return (expense.amount * expense_share(task, expense, orders)).quantize(CENT, rounding=ROUND_HALF_UP)


@precise
def attributed(value, share):
    return str((Decimal(str(value))*share).quantize(CENT, rounding=ROUND_HALF_UP))
