"""Read-only closeout facts shared by task detail and archive validation."""
from decimal import Decimal

from django.db.models import Q, F

from ..attachments.models import AttachmentLink
from ..purchases.models import PurchaseOrder, ReturnRequest
from ..settlement.models import InputInvoice, PaymentRequest, PurchaseExpense, PayableAdjustment, EmployeeAdvance
from ..settlement.queries import expense_row, invoice_row, request_row
from ..settlement.services import summary as order_summary, policy_for, policy_result
from ..settlement.payment_balances import balance
from ..warehouse.models import WarehouseFeedback
from ..shared.serializers import record
from .closeout_costs import order_share, expense_share, expense_cost, attributed

ZERO = Decimal("0")
INACTIVE_REQUESTS = {"withdrawn", "returned", "cancelled"}


def files(kind, object_id):
    return [{"id": str(link.attachment_id), "filename": link.attachment.filename}
            for link in AttachmentLink.objects.filter(object_type=kind, object_id=object_id).select_related("attachment")]


def facts(task, *, ctx=None):
    from ..access.permissions import task_purchases
    query = task_purchases(ctx, task) if ctx is not None else PurchaseOrder.objects.filter(allocations__task=task)
    orders = list(query.exclude(status="cancelled")
                  .select_related("supplier_profile__supplier", "ordered_contract", "generated_contract")
                  .prefetch_related("lines", "reviews").distinct())
    order_ids = [row.pk for row in orders]
    expense_query = PurchaseExpense.objects.filter(Q(allocations__task=task) | Q(allocations__purchase_order_id__in=order_ids) |
        Q(beneficiaries__task_product__task=task) | Q(cost_versions__version=F('cost_version'), cost_versions__lines__task_product__task=task))
    from ..access.reserve_scope import product_ids
    allowed = product_ids(ctx, task) if ctx is not None else None
    if allowed is not None:
        expense_query = expense_query.filter(Q(allocations__purchase_order_id__in=order_ids) |
            Q(beneficiaries__task_product_id__in=allowed) | Q(created_by_user_id=ctx.user_id))
    expenses = list(expense_query.prefetch_related('allocations', 'beneficiaries__task_product', 'cost_versions__lines__task_product').distinct())
    expense_ids = [row.pk for row in expenses]
    invoices = list(InputInvoice.objects.filter(Q(allocations__purchase_order_id__in=order_ids) | Q(allocations__expense_id__in=expense_ids)).prefetch_related("allocations__payment_usages__request", "reviews").distinct())
    advances = list(EmployeeAdvance.objects.filter(Q(purchase_order_id__in=order_ids) | Q(expense_id__in=expense_ids)).prefetch_related('reimbursement_lines__transaction_lines__transaction'))
    requests = list(PaymentRequest.objects.filter(Q(purchase_order_id__in=order_ids) | Q(expense_id__in=expense_ids) | Q(lines__purchase_order_id__in=order_ids) | Q(lines__expense_id__in=expense_ids) |
        Q(lines__employee_advance_id__in=[row.pk for row in advances])).prefetch_related("lines", "transactions__lines").distinct())
    warehouse = list(WarehouseFeedback.objects.filter(is_current=True).filter(Q(task=task) | Q(task_product__task=task) | Q(order_line__allocations__task=task)).select_related("order_line", "task_product").distinct())
    if allowed is not None:
        warehouse = [row for row in warehouse if row.task_product_id in allowed or row.order_line_id and row.order_line.order_id in order_ids]
    return {"orders": orders, "expenses": expenses, "invoices": invoices, "requests": requests, "advances": advances, "warehouse": warehouse,
            "flow": next(iter(task.flow_state.all()), None), "summaries": [order_summary(order) for order in orders],
            "returns": list(ReturnRequest.objects.filter(order_id__in=order_ids).exclude(status__in=["completed", "cancelled"])),
            "adjustments": list(PayableAdjustment.objects.filter(purchase_order_id__in=order_ids))}


def verified_amount(rows, *, order_id=None, expense_id=None):
    return sum((allocation.amount for invoice in rows if invoice.status == "verified"
                for allocation in invoice.allocations.all()
                if (order_id is not None and allocation.purchase_order_id == order_id)
                or (expense_id is not None and allocation.expense_id == expense_id)), ZERO)


def expense_balance(expense, requests):
    paid, reserved = balance(expense=expense, requests=requests)
    return {"paid": str(paid), "reserved": str(reserved), "unpaid": str(max(ZERO, expense.amount-paid)), "available": str(max(ZERO, expense.amount-paid-reserved))}


def payment_request(row):
    result = request_row(row)
    result["remainingAmount"] = str(max(ZERO, row.amount - Decimal(result["paid"])))
    return {**result, "invoiceIds": [str(usage.invoice_id) for usage in row.invoice_usages.select_related("invoice_allocation")], "files": files("payment", row.pk)}


def outbound(task, warehouse):
    products = list(task.products.all())
    return bool(products) and all(
        bool(task.delivered_at) or sum((row.qualified_quantity for row in warehouse
            if row.kind == "finished_issue" and row.task_product_id == product.pk), ZERO) >= product.quantity
        for product in products)


def project(task, ctx):
    if not ctx.can_use_business:
        return {"canView": False, "purchases": [], "expenses": [], "invoices": [], "requests": [], "metrics": {}}
    data = facts(task, ctx=ctx)
    purchases = []
    for order, balance in zip(data["orders"], data["summaries"]):
        own_lines = list(order.lines.filter(allocations__task=task).distinct().order_by("line_no"))
        share = order_share(task, order)
        received = sum((a.amount for invoice in data["invoices"] if invoice.status not in {"void", "rejected"} for a in invoice.allocations.all() if a.purchase_order_id == order.pk), ZERO)
        purchases.append({**balance, "id": str(order.pk), "approved": bool(order.ordered_at or order.status in {"approved", "ordered"}), "buyerUserId": order.buyer_user_id, "supplierId": str(order.supplier_profile.supplier_id) if order.supplier_profile_id else None,
                          "lineId": str(own_lines[0].pk) if own_lines else None, "quantity": str(sum((line.quantity for line in own_lines),ZERO)), "weight": (order.header or {}).get("weight"),
                          "taskShare": str(share), "taskAmount": attributed(balance["netTotal"],share), "receivedInvoice": str(received), "verifiedInvoice": str(verified_amount(data["invoices"], order_id=order.pk)),
                          "missingInvoice": str(max(ZERO, Decimal(balance["netTotal"])-received)),
                          "policy": policy_result(policy_for(order)), "adjustments": [record(row) for row in order.payable_adjustments.all()],
                          "refunds": [record(row) for row in order.supplier_refunds.all()], "refundReceived": str(sum((row.amount for row in order.supplier_refunds.all()),ZERO)),
                          "returnCandidates": [record(row) for row in order.returns.filter(status="completed")]})
    expenses = []
    for expense in data["expenses"]:
        share = expense_share(task,expense,data["orders"])
        received = sum((a.amount for invoice in data["invoices"] if invoice.status not in {"void", "rejected"} for a in invoice.allocations.all() if a.expense_id == expense.pk), ZERO)
        expenses.append({**expense_row(expense), **expense_balance(expense, data["requests"]), "files": files("expense", expense.pk), "taskShare": str(share), "taskAmount": str(expense_cost(task,expense,data['orders'])), "receivedInvoice": str(received),
                         "verifiedInvoice": str(verified_amount(data["invoices"], expense_id=expense.pk)), "missingInvoice": str(max(ZERO, expense.amount-received))})
    active = [row for row in expenses if row["status"] != "void"]
    total = sum((Decimal(row["taskAmount"]) for row in purchases), ZERO)
    expense_total = sum((Decimal(row["taskAmount"]) for row in active), ZERO)
    paid = sum((Decimal(attributed(row["paid"],Decimal(row["taskShare"]))) for row in purchases+active), ZERO)
    reserved = sum((Decimal(attributed(row["reserved"],Decimal(row["taskShare"]))) for row in purchases+active), ZERO)
    from .execution_detail import _person
    documents = [{"id": str(order.pk), "type": "采购合同", "number": order.number, "status": order.status, "content": order.supplier_profile.supplier.name if order.supplier_profile_id else "", "purchaseId": str(order.pk), "files": files("purchase",order.pk)+files("contract",order.ordered_contract_id or order.generated_contract_id) if order.ordered_contract_id or order.generated_contract_id else files("purchase",order.pk)} for order in data["orders"]]
    documents += [{"id":str(row.pk), "type":"仓库回执", "number":(row.source_snapshot or {}).get("documentNumber") or row.external_id, "status":row.status, "content":(row.source_snapshot or {}).get("itemName", ""), "receipt": {**record(row)}, "files":[]} for row in data["warehouse"]]
    documents += [{"id":str(row.pk), "type":"退货与物流", "number":row.number, "status":row.status, "content":row.tracking_number or "待登记物流", "files":files("return",row.pk)} for row in ReturnRequest.objects.filter(order__in=data["orders"])]
    operational_complete = outbound(task, data["warehouse"])
    return {"canView": True, "documents":documents, "purchases": purchases, "expenses": expenses,
            "invoices": [{**invoice_row(row), "allocations": [{**record(link), "availableEvidence": str(max(ZERO, link.amount-sum((usage.amount for usage in link.payment_usages.all() if usage.request.status not in INACTIVE_REQUESTS),ZERO)))} for link in row.allocations.all()], "reviews": [{**record(review),"reviewerName":_person(ctx,review.reviewed_by_user_id)} for review in row.reviews.all()], "files": files("invoice", row.pk)} for row in data["invoices"]],
            "requests": [payment_request(row) for row in data["requests"]],
            "outboundComplete": operational_complete, "operationalComplete": operational_complete, "canConfirmNoExternal": bool(task.execution_mode == "product_flow" and not purchases and not task.products.filter(bom_runs__lines__dispositions__action__in=["purchase", "outsource"]).exists() and not (data["flow"] and data["flow"].no_external_purchase)),
            "expenseConfirmed": bool(data["flow"] and data["flow"].expense_confirmed_at), "noExternalPurchase": bool(data["flow"] and data["flow"].no_external_purchase),
            "metrics": {"purchaseTotal": str(total), "expenseTotal": str(expense_total), "totalCost": str(total+expense_total), "paid": str(paid), "reserved": str(reserved), "unpaid": str(max(ZERO,total+expense_total-paid)),
                        "invoiceReceived": str(sum((Decimal(attributed(row["receivedInvoice"],Decimal(row["taskShare"]))) for row in purchases+active), ZERO)),
                        "invoiceMissing": str(sum((Decimal(attributed(row["missingInvoice"],Decimal(row["taskShare"]))) for row in purchases+active), ZERO)),
                        "invoiceVerified": str(sum((Decimal(attributed(row["verifiedInvoice"],Decimal(row["taskShare"]))) for row in purchases+active), ZERO))}}
