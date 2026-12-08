from ..shared.money import precise
from decimal import Decimal

from django.db.models import Q

from ..purchases.models import ArrivalFollowup
from ..settlement.models import InputInvoice, PaymentRequest, PaymentTransaction, PurchaseExpense
from ..shared.serializers import record
from ..warehouse.models import WarehouseFeedback


def related_facts(orders, params):
    def included(day):
        return (not params.get("startDate") or day >= params["startDate"]) and (not params.get("endDate") or day <= params["endDate"])
    inbound, followups = [], []
    for fact in WarehouseFeedback.objects.filter(order_line__order__in=orders, is_current=True).select_related("order_line__order"):
        if not included(fact.as_of.date()): continue
        line = fact.order_line
        inbound.append({"id": str(fact.pk), "factType": "到货 / 入库", "factDate": fact.as_of.date().isoformat(), "label": fact.external_id,
                        "content": f"{line.item_name} · 到货 {fact.received_quantity} {line.unit}", "status": fact.status, "amount": str((line.line_amount * min(fact.received_quantity, line.quantity) / line.quantity).quantize(Decimal('.000001'), rounding='ROUND_HALF_UP')) if line.quantity else "0.000000", "orderId": str(line.order_id), "ledgerId": str(fact.ledger_id)})
    for row in ArrivalFollowup.objects.filter(order__in=orders).select_related("order", "order_line"):
        if included(row.created_at.date()):
            followups.append({"id": str(row.pk), "factType": "采购跟进", "factDate": row.created_at.date().isoformat(), "label": row.order.number,
                              "content": row.note or row.delay_reason or row.order_line.item_name, "status": "已记录", "orderId": str(row.order_id), "ledgerId": str(row.ledger_id)})
    return {"inbound": inbound, "followups": followups}


def settlement_records(order_ids, params):
    """Read each fact by its own date; mixed payments expose only related lines."""
    targets = set(order_ids)
    def dated(query, field):
        if params.get("startDate"):
            query = query.filter(**{f"{field}__gte": params["startDate"]})
        if params.get("endDate"):
            query = query.filter(**{f"{field}__lte": params["endDate"]})
        return query
    invoices = dated(InputInvoice.objects.filter(allocations__purchase_order_id__in=targets).distinct(), "invoice_date")
    expenses = dated(PurchaseExpense.objects.filter(allocations__purchase_order_id__in=targets).distinct(), "registered_date")
    requests = PaymentRequest.objects.filter(Q(purchase_order_id__in=targets) | Q(lines__purchase_order_id__in=targets)).distinct()
    payments = dated(PaymentTransaction.objects.filter(request__in=requests).prefetch_related("lines__request_line", "request__lines"), "payment_date")
    request_rows, payment_rows = [], []
    for row in dated(requests, "requested_date").prefetch_related("lines"):
        lines = list(row.lines.all())
        portion = sum((line.amount for line in lines if line.purchase_order_id in targets), Decimal(0)) if lines else row.amount
        if portion:
            request_rows.append({**record(row), "amount": str(portion)})
    for row in payments:
        allocations = list(row.lines.all())
        request_lines = list(row.request.lines.all())
        if allocations:
            portion = sum((line.amount for line in allocations if line.request_line.purchase_order_id in targets), Decimal(0))
        elif request_lines:
            portion = row.amount if len(request_lines) == 1 and request_lines[0].purchase_order_id in targets else Decimal(0)
        else:
            portion = row.amount if row.request.purchase_order_id in targets else Decimal(0)
        if portion:
            payment_rows.append({**record(row), "amount": str(portion), "number": row.number or row.bank_voucher or str(row.pk), "status": "已作废" if row.is_void else "已付款"})
    return {"invoices": [record(row) for row in invoices], "expenses": [record(row) for row in expenses], "paymentRequests": request_rows, "payments": payment_rows}
