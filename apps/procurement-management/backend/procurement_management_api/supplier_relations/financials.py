"""Supplier dashboard uses actual cumulative receipts and settlement allocations."""
from decimal import Decimal

from ..warehouse.models import WarehouseFeedback


def financial_summary(orders):
    from .queries import _money, _order_invoiced, _order_payment, contract_total, payable_total
    totals = {key: Decimal(0) for key in ("orderAmount", "arrivalDueAmount", "arrivalAmount", "returnAmount", "unreceivedAmount", "invoiceDueAmount", "invoiceIssuedAmount", "invoiceUnissuedAmount", "payableAmount", "paidAmount", "unpaidAmount")}
    facts = {str(f.order_line_id): f for f in WarehouseFeedback.objects.filter(order_line__order__in=orders, is_current=True)}
    missing = 0
    for order in orders:
        total = contract_total(order)
        paid, invoiced = _order_payment(order), _order_invoiced(order)
        for key in ("orderAmount", "arrivalDueAmount", "invoiceDueAmount"):
            totals[key] += total
        payable = payable_total(order)
        totals["payableAmount"] += payable
        totals["paidAmount"] += paid
        totals["unpaidAmount"] += max(Decimal(0), payable - paid)
        totals["invoiceIssuedAmount"] += invoiced
        totals["invoiceUnissuedAmount"] += max(Decimal(0), total - invoiced)
        for line in order.lines.all():
            fact = facts.get(str(line.pk))
            if fact is None:
                missing += 1
                continue
            unit_amount = line.line_amount / line.quantity if line.quantity else Decimal(0)
            returned = sum((Decimal(str(fact.source_snapshot.get(key) or 0)) for key in ("returnedPostedQuantity", "returnedUnpostedQuantity")), Decimal(0))
            arrived = min(line.quantity, fact.received_quantity)
            totals["arrivalAmount"] += _money(arrived * unit_amount)
            totals["returnAmount"] += _money(returned * unit_amount)
            totals["unreceivedAmount"] += _money(max(Decimal(0), line.quantity - arrived + returned) * unit_amount)
    result = {key: str(_money(value)) for key, value in totals.items()}
    result.update({"arrivalComplete": missing == 0, "missingReceiptLines": missing})
    if missing:
        # Known amounts remain available separately; unknown totals must not read as zero.
        for key in ("arrivalAmount", "returnAmount", "unreceivedAmount"):
            result[f"known{key[0].upper()}{key[1:]}"] = result[key]
            result[key] = None
    return result
