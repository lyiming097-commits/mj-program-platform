"""Atomic allocations and fixed invoice integrity checks."""
from decimal import Decimal
from django.db import transaction
from ..access.permissions import visible_tasks
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..tasks.models import ProcurementTask
from ..tasks.mutation_guards import require_mutable
from ..shared.errors import require
from ..shared.services import check_version, same_ledger
from .models import ExpenseAllocation, InvoiceAllocation, PurchaseExpense


@transaction.atomic
def allocate_expense(ctx, data):
    from . import services as domain
    domain.ensure_write(ctx)
    expense = domain.expense_for(ctx, data["expenseId"], lock=True)
    require_mutable(expense=expense, expense_edit=True)
    same_ledger(expense, data.get("ledgerId", expense.ledger_id))
    check_version(expense, data.get("expectedVersion"))
    require(expense.status == "registered", "费用已作废")
    entries = data.get("items") or [data]
    prepared, seen, total = [], set(), Decimal("0")
    for entry in entries:
        order_id, task_id = entry.get("purchaseOrderId"), entry.get("taskId")
        require(bool(order_id) ^ bool(task_id), "费用分摊目标必须是采购单或任务之一")
        key = (str(order_id or ""), str(task_id or ""))
        require(key not in seen, "分摊目标重复")
        seen.add(key)
        order = domain.settlement_orders(ctx).filter(pk=order_id).first() if order_id else None
        task = visible_tasks(ctx).filter(pk=task_id).first() if task_id else None
        require(order or task, "分摊目标不存在或无权访问", code="NOT_FOUND", status=404)
        require_mutable(task=task, order=order, expense_edit=True)
        same_ledger(order or task, expense.ledger_id)
        value = domain.money(entry["amount"])
        total += value
        prepared.append((order, task, value))
    used = sum((domain.money(row.amount) for row in expense.allocations.all()), Decimal("0"))
    require(used + total <= domain.money(expense.amount), "费用分摊超过费用金额")
    rows = [ExpenseAllocation.objects.create(ledger_id=expense.ledger_id, expense=expense,
        purchase_order=order, task=task, amount=value, allocated_by_user_id=ctx.user_id, created_by_user_id=ctx.user_id)
        for order, task, value in prepared]
    expense.row_version += 1
    expense.updated_by_user_id = ctx.user_id
    expense.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    from ..settings.timing import finish_node
    if used + total == domain.money(expense.amount):
        finish_node(expense, "expense")
    from .timing import sync
    sync(ctx, expense, entered=("expense",))
    results = [{"id": str(row.pk), "expenseId": str(expense.pk), "amount": str(row.amount), "version": str(expense.row_version)} for row in rows]
    return {"items": results, "expenseId": str(expense.pk), "version": str(expense.row_version)} if "items" in data else results[0]


def validate_invoice_match(invoice, order, expense, data):
    from . import services as domain
    require(invoice.purpose == "mixed" or (invoice.purpose == "goods" and order) or (invoice.purpose == "expense" and expense), "发票用途与关联单据类型不一致", code="INVOICE_PURPOSE_MISMATCH")
    issuer = order.supplier_profile.supplier.name if order else expense.issuer_name
    require(invoice.issuer_name == issuer, '发票开票方与正式来源不一致', code='INVOICE_ISSUER_MISMATCH')
    value = domain.money(data["amount"])
    query = InvoiceAllocation.objects.exclude(invoice__status="void")
    if order:
        require(order.generated_contract_id or order.ordered_contract_id, '采购或委外须先制作合同再关联发票', code='INVOICE_CONTRACT_REQUIRED')
        # The parent lock protects shared remaining capacity across different invoices.
        order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
        remaining = domain.contract_total(order) - sum((domain.money(row.amount) for row in query.filter(purchase_order=order)), Decimal("0"))
        if data.get("purchaseOrderLineId"):
            line = PurchaseOrderLine.objects.get(pk=data["purchaseOrderLineId"], order=order)
            line_remaining = domain.money(line.line_amount) - sum((domain.money(row.amount) for row in query.filter(purchase_order_line=line)), Decimal("0"))
            remaining = min(remaining, line_remaining)
    else:
        expense = PurchaseExpense.objects.select_for_update().get(pk=expense.pk)
        remaining = domain.money(expense.amount) - sum((domain.money(row.amount) for row in query.filter(expense=expense)), Decimal("0"))
    require(value <= remaining, "发票匹配超过业务单据剩余可匹配金额", code="INVOICE_TARGET_AMOUNT_EXCEEDED")


def validate_invoice_review(invoice):
    from ..settings.policy import require_supplier
    require(invoice.issuer_supplier_id, "核验前请关联开票供应商", code="INVOICE_SUPPLIER_REQUIRED")
    require_supplier(invoice.ledger_id, invoice.issuer_supplier_id)
    allocations = list(invoice.allocations.all())
    if invoice.purpose == "goods":
        valid = allocations and all(row.purchase_order_id for row in allocations)
    elif invoice.purpose == "expense":
        valid = allocations and all(row.expense_id for row in allocations)
    else:
        valid = any(row.purchase_order_id for row in allocations) and any(row.expense_id for row in allocations)
    require(valid, "发票须按货款、辅费或混合用途完整关联对应业务单据", code="INVOICE_ALLOCATION_REQUIRED")
