from ..shared.money import precise
from decimal import Decimal

from ..shared.serializers import record
from .models import InputInvoice, PaymentRequest, PurchaseExpense
from .services import summary
from ..settings.timing import timing_payload
from .read_models import (allocation_row, expense_projection, files,
                          invoice_material_status, purchase_row, request_projection)


@precise
def expense_row(row, *, workspace=False):
    result = {**record(row), **timing_payload(row)}
    result.update({"allocationTotal": str(sum((link.amount for link in row.allocations.all()), Decimal("0.000000"))), "allocationCount": row.allocations.count(), "allocations": [record(link) for link in row.allocations.all()]})
    if workspace:
        result.update(expense_projection(row))
    return result


@precise
def invoice_row(row, *, workspace=False):
    result = {**record(row), **timing_payload(row)}
    if not workspace:
        result.update({"allocationTotal": str(sum((link.amount for link in row.allocations.all()), Decimal("0.000000"))), "allocationCount": row.allocations.count(), "reviewCount": row.reviews.count(), "allocations": [record(link) for link in row.allocations.all()], "reviews": [record(review) for review in row.reviews.all()]})
        return result
    allocations = list(row.allocations.select_related("purchase_order", "expense").prefetch_related("payment_usages__request"))
    allocated = sum((link.amount for link in allocations), Decimal("0.000000"))
    originals = files("invoice", row.pk)
    result.update({"allocationTotal": str(allocated), "allocationCount": len(allocations),
                   "reviewCount": row.reviews.count(), "allocations": [allocation_row(link) for link in allocations],
                   "reviews": [record(x) for x in row.reviews.all()], "files": originals,
                   "materialStatus": invoice_material_status(row, allocated, originals),
                   "usedForPayment": row.payment_usages.exists()})
    return result


@precise
def request_row(row, *, workspace=False):
    result = {**record(row), **timing_payload(row)}
    result.update({"paid": str(sum((x.amount for x in row.transactions.filter(is_void=False)), Decimal("0.000000"))), "lineCount": row.lines.count(), "invoiceUsageCount": row.invoice_usages.count(), "transactions": [record(x) for x in row.transactions.all()], "lines": [record(x) for x in row.lines.all()]})
    if workspace:
        result.update(request_projection(row))
    return result


def expense_ledger_row(row):
    return expense_row(row, workspace=True)


def invoice_ledger_row(row):
    return invoice_row(row, workspace=True)


def request_ledger_row(row):
    return request_row(row, workspace=True)


@precise
def payment_overview(ctx, ledger_id=None):
    from .services import settlement_orders
    orders = settlement_orders(ctx)
    if ledger_id:
        orders = orders.filter(ledger_id=ledger_id)
    rows = [summary(row) for row in orders]
    from .services import requests_for
    requests = requests_for(ctx)
    if ledger_id:
        requests = requests.filter(ledger_id=ledger_id)
    return {"summary": {"purchaseCount": len(rows), "total": str(sum((Decimal(r["netTotal"]) for r in rows), Decimal("0.000000"))), "paid": str(sum((Decimal(r["paid"]) for r in rows), Decimal("0.000000"))), "available": str(sum((Decimal(r["available"]) for r in rows), Decimal("0.000000"))), "requestCount": requests.count(),
                        "unpaid": str(sum((Decimal(r["unpaid"]) for r in rows), Decimal("0.000000"))),
                        "refund": str(sum((Decimal(r["refund"]) for r in rows), Decimal("0.000000"))),
                        "pendingCount": requests.filter(status__in=["pool", "running", "partial"]).count()}, "purchases": rows}
