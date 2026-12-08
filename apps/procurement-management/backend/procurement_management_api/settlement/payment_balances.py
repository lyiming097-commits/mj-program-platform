"""Balances by allocated payable; a mixed payment is never counted twice."""
from decimal import Decimal
from django.db.models import Q, Sum
from .models import PaymentRequest

ZERO = Decimal("0")
INACTIVE = {"withdrawn", "returned", "cancelled"}


def balance(*, order=None, expense=None, requests=None):
    field, target = ("purchase_order_id", order.pk) if order is not None else ("expense_id", expense.pk)
    if requests is None:
        requests = PaymentRequest.objects.filter(Q(**{field: target}) | Q(**{f"lines__{field}": target})).distinct().prefetch_related("lines", "transactions__lines")
    paid = reserved = ZERO
    for request in requests:
        lines = list(request.lines.all())
        relevant = [line for line in lines if getattr(line, field) == target]
        if lines and not relevant:
            continue
        if not lines and getattr(request, field) != target:
            continue
        amount = sum((line.amount for line in relevant), ZERO) if lines else request.amount
        ids = {line.pk for line in relevant}
        actual = ZERO
        for tx in request.transactions.all():
            if tx.is_void:
                continue
            allocations = list(tx.lines.all())
            if allocations:
                actual += sum((line.amount for line in allocations if line.request_line_id in ids), ZERO)
            elif not lines or len(lines) == 1:
                # Legacy single-target payments predate transaction allocations.
                actual += tx.amount
        paid += actual
        if request.status not in INACTIVE:
            reserved += max(ZERO, amount - actual)
    # A reimbursement settles the employee, never the supplier for a second time.
    from .models import EmployeeAdvance
    paid += EmployeeAdvance.objects.filter(**{field: target}).aggregate(total=Sum('amount'))['total'] or ZERO
    return paid, reserved
