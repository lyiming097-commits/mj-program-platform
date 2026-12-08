from ..shared.money import precise
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..settlement.payment_balances import balance
from ..settlement.services import settlement_orders, money
from ..shared.serializers import record
from .models import AgreementReceipt, SupplierAgreement, SupplierSettlementDefault


EXCLUDED_ORDER_STATUSES = {"draft", "cancelled", "canceled", "void", "rejected", "returned"}
ELIGIBLE_AGREEMENT_STATUSES = {"approved", "ordered", "partially_received", "received", "completed", "closed", "running"}


def _money(value):
    return money(value)


def order_date(order):
    return order.ordered_at.date() if order.ordered_at else order.created_at.date()


def contract_total(order):
    contract = order.ordered_contract or order.generated_contract
    if contract:
        return _money(contract.total_amount)
    return _money(sum((line.line_amount for line in order.lines.all()), Decimal("0")))


def order_queryset(ctx, ledger_id=None, supplier_id=None):
    query = settlement_orders(ctx).select_related("generated_contract", "ledger").prefetch_related(
        "lines", "payment_requests__lines", "payment_requests__transactions__lines",
        "payment_request_lines__request__lines", "payment_request_lines__request__transactions__lines",
        "invoice_allocations__invoice", "payable_adjustments",
    )
    if ledger_id:
        query = query.filter(ledger_id=ledger_id)
    if supplier_id:
        query = query.filter(supplier_profile__supplier_id=supplier_id)
    return query


def supplier_profiles(ctx, ledger_id=None):
    query = SupplierLedgerProfile.objects.select_related("supplier", "ledger")
    if not ctx.can_use_business:
        visible_supplier_ids = order_queryset(ctx).values("supplier_profile__supplier_id")
        query = query.filter(supplier_id__in=visible_supplier_ids)
    return query


def supplier_for(ctx, supplier_id, ledger_id=None):
    profiles = supplier_profiles(ctx, ledger_id).filter(supplier_id=supplier_id)
    return profiles


def _order_payment(order):
    requests = {row.pk: row for row in order.payment_requests.all()}
    requests.update({line.request_id: line.request for line in order.payment_request_lines.all()})
    paid, _ = balance(order=order, requests=requests.values())
    return _money(paid)


def _order_invoiced(order):
    return _money(sum((row.amount for row in order.invoice_allocations.all() if row.invoice.status not in {"void", "rejected"}), Decimal("0")))


def payable_total(order):
    return max(Decimal(0), contract_total(order) - sum((row.amount for row in order.payable_adjustments.all()), Decimal(0)))


def order_row(order, include_lines=False):
    total = contract_total(order)
    paid = _order_payment(order)
    result = {
        "id": str(order.pk),
        "orderId": str(order.pk),
        "number": order.number,
        "ledgerId": str(order.ledger_id),
        "ledgerName": order.ledger.name,
        "ledgerCode": order.ledger.code,
        "supplierId": str(order.supplier_profile.supplier_id) if order.supplier_profile_id else None,
        "status": order.status,
        "orderDate": order_date(order).isoformat(),
        "createdAt": order.created_at.isoformat(),
        "requiredDate": order.required_date.isoformat() if order.required_date else None,
        "totalAmount": str(total),
        "paidAmount": str(paid),
        "unpaidAmount": str(max(Decimal("0"), payable_total(order) - paid)),
        "invoicedAmount": str(_order_invoiced(order)),
        "unbilledAmount": str(max(Decimal("0"), total - _order_invoiced(order))),
        "buyerUserId": order.buyer_user_id,
        "content": "、".join(dict.fromkeys(line.item_name for line in order.lines.all())),
        "supplierName": order.supplier_profile.supplier.name if order.supplier_profile_id else "",
    }
    if include_lines:
        result["lines"] = [record(line) for line in order.lines.order_by("line_no")]
    return result


@precise
def agreement_metric(agreement, orders):
    amount_total = Decimal("0")
    quantity_total = Decimal("0")
    for order in orders:
        for line in order.lines.all():
            if agreement.item_name and line.item_name != agreement.item_name:
                continue
            if agreement.item_code and line.item_code != agreement.item_code:
                continue
            if agreement.model and line.model != agreement.model:
                continue
            if agreement.unit and line.unit != agreement.unit:
                continue
            amount_total += line.line_amount or Decimal("0")
            quantity_total += line.quantity or Decimal("0")
    return _money(amount_total), quantity_total.quantize(Decimal("0.0001"))


@precise
def agreement_row(agreement, orders=None):
    if agreement.return_category:
        from .return_queries import rows_for
        return rows_for([agreement], timezone.now())[0]
    orders = list(orders if orders is not None else order_queryset_for_agreement(agreement))
    amount_total, quantity_total = agreement_metric(agreement, orders)
    receipt_amount = sum((x.amount for x in agreement.receipts.all()), Decimal("0"))
    receipt_quantity = sum((x.quantity for x in agreement.receipts.all()), Decimal("0"))
    achieved = (agreement.threshold_amount is not None and amount_total >= agreement.threshold_amount) or (agreement.threshold_quantity is not None and quantity_total >= agreement.threshold_quantity)
    status = "fulfilled" if achieved and agreement.status not in {"closed"} else agreement.status
    return {
        **record(agreement),
        "supplierId": str(agreement.supplier_id),
        "agreementType": agreement.agreement_type,
        "metric": agreement.metric,
        "thresholdAmount": str(agreement.threshold_amount) if agreement.threshold_amount is not None else None,
        "thresholdQuantity": str(agreement.threshold_quantity) if agreement.threshold_quantity is not None else None,
        "returnAmount": str(agreement.return_amount) if agreement.return_amount is not None else None,
        "progressAmount": str(amount_total),
        "progressQuantity": str(quantity_total),
        "progress": str(amount_total if agreement.metric == "amount" else quantity_total),
        "achieved": achieved,
        "displayStatus": status,
        "receiptAmount": str(receipt_amount),
        "receiptQuantity": str(receipt_quantity),
        "remainingAmount": str(max(Decimal(0), (agreement.return_amount or Decimal(0)) - receipt_amount)),
        "summaryStatus": "closed" if agreement.status == "closed" else "completed" if agreement.return_amount is not None and receipt_amount >= agreement.return_amount else "partial" if receipt_amount > 0 else "requested" if agreement.requested_at else "eligible" if achieved else "future" if timezone.localdate() < agreement.effective_from else "expired" if timezone.localdate() > agreement.effective_to else "tracking",
    }


def order_queryset_for_agreement(agreement):
    return PurchaseOrder.objects.filter(
        supplier_profile__supplier_id=agreement.supplier_id,
        status__in=ELIGIBLE_AGREEMENT_STATUSES,
    ).filter(
        Q(ordered_at__date__gte=agreement.effective_from, ordered_at__date__lte=agreement.effective_to)
        | Q(ordered_at__isnull=True, created_at__date__gte=agreement.effective_from, created_at__date__lte=agreement.effective_to)
    ).prefetch_related("lines")


def settlement_sources(supplier_id, ledger_id=None):
    from .settlement_profiles import settlement_sources as sources
    return sources(supplier_id, ledger_id)


def overview(ctx, supplier_id, params):
    from .overview_queries import overview as supplier_overview
    return supplier_overview(ctx, supplier_id, params)


def records(ctx, supplier_id, params):
    all_orders = list(order_queryset(ctx, None, supplier_id))
    orders = all_orders
    start, end = params.get("startDate"), params.get("endDate")
    if start or end:
        orders = [row for row in orders if (not start or order_date(row) >= start) and (not end or order_date(row) <= end)]
    order_ids = [row.pk for row in all_orders]
    from .fact_queries import related_facts, settlement_records
    from .import_queries import history_records
    result = {**related_facts(all_orders, params), **settlement_records(order_ids, params), "imported": history_records(ctx, supplier_id, params), "orders": [order_row(row) for row in orders], "pendingModules": [{"type": "refund", "label": "供应商退款", "status": "待接入"}, {"type": "agreementCredit", "label": "合作约定抵扣", "status": "待接入"}]}
    from ..catalogs.models import Ledger
    sources = {str(row.pk): row for row in Ledger.objects.all()}
    for key in ("orders", "invoices", "payments", "paymentRequests", "expenses", "inbound", "followups", "imported"):
        for row in result.get(key, []):
            source = sources.get(row.get("ledgerId"))
            if source:
                row.update(ledgerName=source.name, ledgerCode=source.code)
    return result
