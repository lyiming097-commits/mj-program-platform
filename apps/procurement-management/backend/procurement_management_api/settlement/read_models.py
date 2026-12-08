"""Business projections for the settlement ledger, without changing accounting facts."""
from decimal import Decimal
from django.db.models import Q

from ..attachments.models import AttachmentLink
from ..shared.serializers import record
from .models import PayableAdjustment
from .payment_balances import balance
from .services import policy_for, policy_result, summary

ZERO = Decimal("0.000000")
INACTIVE = {"withdrawn", "returned", "cancelled"}


def files(kind, pk):
    return [{"id": str(link.attachment_id), "filename": link.attachment.filename,
             "contentType": link.attachment.content_type, "size": link.attachment.size}
            for link in AttachmentLink.objects.filter(object_type=kind, object_id=pk)
            .select_related("attachment")]


def allocation_row(link):
    result = record(link)
    order = link.purchase_order
    expense = getattr(link, "expense", None)
    task = getattr(link, "task", None)
    result.update({"purchaseNumber": order.number if order else "",
                   "expenseNumber": expense.number if expense else "",
                   "taskNumber": task.number if task else ""})
    if hasattr(link, "payment_usages"):
        used = sum((usage.amount for usage in link.payment_usages.all()
                    if usage.request.status not in INACTIVE), ZERO)
        result["availableEvidence"] = str(max(ZERO, link.amount-used))
    return result


def invoice_material_status(row, allocated, originals):
    if row.status == "void":
        return "void"
    if not all((row.invoice_number, row.issuer_name, row.invoice_date, row.invoice_type)):
        return "unconfirmed"
    if not originals:
        return "missing_original"
    if allocated <= 0:
        return "unlinked"
    return "partial" if allocated < row.total_amount else "linked"


def purchase_row(order):
    policy_record = policy_for(order)
    result = summary(order, policy=policy_record)
    policy = policy_result(policy_record)
    lines = list(order.lines.all())
    allocations = list(order.allocations.select_related("task").prefetch_related("task__sources__document"))
    tasks = {str(link.task_id): link.task.number for link in allocations}
    documents = {str(source.document_id): source.document
                 for link in allocations for source in link.task.sources.all()}
    def joined(field):
        return "、".join(dict.fromkeys(getattr(document, field) for document in documents.values()
                                     if getattr(document, field)))
    header = order.header or {}
    profile = order.supplier_profile
    supplier = profile.supplier if profile else None
    # Quantities and weights must come from actual source fields, never estimates.
    result.update({"id": str(order.pk), "ledgerId": str(order.ledger_id),
                   "sourceOrderNo": "、".join(tasks.values()),
                   "sourceCustomer": joined("customer_name"), "sourceOrderName": joined("title"),
                   "sourceDepartment": joined("department_name"), "sourceOwner": joined("requester_name"),
                   "sourceOriginType": "、".join(dict.fromkeys({"sales": "销售任务", "internal": "内部需求", "stock": "备库需求", "purchase": "采购需求"}.get(document.kind, document.kind) for document in documents.values())),
                   "content": "、".join(dict.fromkeys(line.item_name for line in lines)),
                   "buyerUserId": order.buyer_user_id,
                   "buyerName": header.get("buyer", ""),
                   "quantity": str(sum((line.quantity for line in lines), ZERO)),
                   "weight": header.get("weight"),
                   "arrivalStatus": header.get("arrivalStatus") or (
                       "合格入库" if Decimal(result["qualified"]) >= Decimal(result["total"]) > 0
                       else "部分合格入库" if Decimal(result["qualified"]) > 0 else "待到货"),
                   "approved": bool(order.ordered_contract_id or order.status in {"approved", "ordered"}),
                   "contractVersionId": str(order.ordered_contract_id) if order.ordered_contract_id else None,
                   "refundReceived": str(sum((row.amount for row in order.supplier_refunds.all()), ZERO)),
                   "policy": policy, "settlementText": policy["effectiveSettlementText"],
                   "effectiveSettlementText": policy["effectiveSettlementText"], "settlementSource": policy["settlementSource"],
                   "bankName": (profile.settlement_snapshot or {}).get("bankName", "") if profile else "",
                   "bankAccount": (profile.settlement_snapshot or {}).get("bankAccount", "") if profile else "",
                   "payeeName": supplier.name if supplier else ""})
    received = sum((link.amount for link in order.invoice_allocations.exclude(invoice__status="void")), ZERO)
    result["missingInvoice"] = str(max(ZERO, Decimal(result["netTotal"])-received))
    return result


def expense_projection(row):
    from .document_edits import expense_locks
    allocations = list(row.allocations.select_related("purchase_order", "task"))
    total = sum((link.amount for link in allocations), ZERO)
    paid, reserved = balance(expense=row)
    invoice_links = list(row.invoice_allocations.exclude(invoice__status="void").select_related("invoice"))
    received = sum((link.amount for link in invoice_links), ZERO)
    originals = all(files("invoice", link.invoice_id) for link in invoice_links) if invoice_links else False
    return {**expense_locks(row), "allocationTotal": str(total), "allocationCount": len(allocations),
            "allocations": [allocation_row(link) for link in allocations],
            "unallocated": str(max(ZERO, row.amount-total)), "paid": str(paid),
            "reserved": str(reserved), "available": str(max(ZERO, total-paid-reserved)),
            "missingInvoice": str(max(ZERO, row.amount-received)),
            "invoiceComplete": bool(received >= row.amount and originals),
            "invoices": [{"id": str(link.invoice_id), "invoiceNumber": link.invoice.invoice_number,
                          "status": link.invoice.status, "amount": str(link.amount)} for link in invoice_links],
            "files": files("expense", row.pk)}


def request_projection(row):
    paid = sum((tx.amount for tx in row.transactions.all() if not tx.is_void), ZERO)
    usages = [{**record(link), "invoiceNumber": link.invoice.invoice_number,
               "invoiceStatus": link.invoice.status, "files": files("invoice", link.invoice_id)}
              for link in row.invoice_usages.select_related("invoice")]
    covered = sum((Decimal(link["amount"]) for link in usages if link["invoiceStatus"] == "verified" and link["files"]), ZERO)
    return {"remainingAmount": str(max(ZERO, row.amount-paid)),
            "purchaseNumber": row.purchase_order.number if row.purchase_order_id else "",
            "expenseNumber": row.expense.number if row.expense_id else "",
            "invoiceUsages": usages, "invoiceIds": list(dict.fromkeys(link["invoiceId"] for link in usages)),
            "invoiceMissing": str(max(ZERO, row.amount-covered)),
            "invoiceComplete": covered >= row.amount,
            "files": files("payment", row.pk)}


def purchase_detail(ctx, order):
    from .queries import (request_ledger_row as request_row, invoice_ledger_row as invoice_row,
                          expense_ledger_row as expense_row)
    from .services import requests_for
    from ..supplier_relations.models import AgreementReceipt
    from .models import InputInvoice, PurchaseExpense
    credits = AgreementReceipt.objects.filter(
        agreement__supplier_id=order.supplier_profile.supplier_id,
        agreement__status__in=["fulfilled", "closed"], amount__gt=0,
    ).exclude(pk__in=list(PayableAdjustment.objects.exclude(agreement_receipt_id="").values_list("agreement_receipt_id", flat=True))) if order.supplier_profile_id else []
    expenses = PurchaseExpense.objects.filter(allocations__purchase_order=order).distinct()
    invoices = InputInvoice.objects.filter(Q(allocations__purchase_order=order) | Q(allocations__expense__in=expenses)).distinct()
    return {"summary": purchase_row(order), "policy": policy_result(policy_for(order)),
            "lines": [record(line) for line in order.lines.order_by("line_no")],
            "requests": [request_row(row) for row in requests_for(ctx).filter(
                Q(purchase_order=order) | Q(lines__purchase_order=order)).distinct()],
            "expenses": [expense_row(row) for row in expenses],
            "invoices": [invoice_row(row) for row in invoices],
            "adjustments": [record(row) for row in order.payable_adjustments.all()],
            "refunds": [record(row) for row in order.supplier_refunds.all()],
            "returnCandidates": [record(row) for row in order.returns.filter(status="completed")],
            "creditCandidates": [record(row) for row in credits]}


def request_history(row):
    from ..audit.models import BusinessAction
    events = [{"action": "提交申请", "at": row.created_at.isoformat(),
               "userId": row.requester_user_id, "note": row.note}]
    for field, action, user, note in [
        ("accepted_at", "财务受理", row.accepted_by_user_id, ""),
        ("returned_at", "财务退回", row.updated_by_user_id, row.return_reason),
        ("withdrawn_at", "撤回申请", row.requester_user_id, ""),
    ]:
        at = getattr(row, field)
        if at:
            events.append({"action": action, "at": at.isoformat(), "userId": user, "note": note})
    for tx in row.transactions.all():
        events.append({"action": "更正付款流水" if tx.replaces_transaction_id else "登记实际付款",
                       "at": tx.registered_at.isoformat(), "userId": tx.registered_by_user_id,
                       "note": tx.correction_reason or tx.note, "number": tx.number,
                       "amount": str(tx.amount)})
    for action in BusinessAction.objects.filter(ledger_id=row.ledger_id, object_type="paymentrequest",
                                                object_id=row.pk, action="provide_payment_invoices"):
        events.append({"action": "提供 / 补发票", "at": action.created_at.isoformat(),
                       "userId": action.effective_user_id,
                       "note": f"补充 {action.detail.get('count', 0)} 项发票分摊证据"})
    return sorted(events, key=lambda event: event["at"])
