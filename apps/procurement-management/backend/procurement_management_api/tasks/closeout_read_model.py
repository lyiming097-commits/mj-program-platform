"""Batch the financial completion checks needed by workflow lists."""
from collections import defaultdict

from django.db.models import Q

from ..purchases.models import PurchaseOrder
from ..settlement.models import InputInvoice, PaymentRequest, PurchaseExpense, SettlementPolicy, EmployeeAdvance
from ..settlement.services import summary
from .archive_checks import financial_completion


def prepare_financial_checks(tasks):
    flows = {task.pk: next(iter(task.flow_state.all()), None) for task in tasks}
    ready = {task.pk: task for task in tasks if flows[task.pk] and flows[task.pk].expense_confirmed_at}
    orders_by_task = defaultdict(list)
    orders = list(PurchaseOrder.objects.filter(allocations__task_id__in=ready).exclude(status="cancelled").distinct()
        .select_related("ordered_contract", "generated_contract", "supplier_profile__supplier")
        .prefetch_related("lines", "allocations", "payable_adjustments", "supplier_refunds", "settlement_policies")) if ready else []
    for order in orders:
        for task_id in {row.task_id for row in order.allocations.all()} & ready.keys():
            orders_by_task[task_id].append(order)
    order_ids = {order.pk for order in orders}
    expenses = list(PurchaseExpense.objects.filter(Q(allocations__task_id__in=ready) |
        Q(allocations__purchase_order_id__in=order_ids) | Q(beneficiaries__task_product__task_id__in=ready)).distinct()
        .prefetch_related("allocations", 'beneficiaries__task_product')) if ready else []
    expense_ids = {row.pk for row in expenses}
    invoices = list(InputInvoice.objects.filter(Q(allocations__purchase_order_id__in=order_ids) |
        Q(allocations__expense_id__in=expense_ids)).distinct().prefetch_related("allocations")) if order_ids or expense_ids else []
    advances = list(EmployeeAdvance.objects.filter(Q(purchase_order_id__in=order_ids) | Q(expense_id__in=expense_ids)))
    requests = list(PaymentRequest.objects.filter(Q(purchase_order_id__in=order_ids) | Q(expense_id__in=expense_ids) |
        Q(lines__purchase_order_id__in=order_ids) | Q(lines__expense_id__in=expense_ids) | Q(lines__employee_advance_id__in=[row.pk for row in advances]))
        .distinct().prefetch_related("lines", "transactions__lines")) if order_ids or expense_ids else []
    summaries = {order.pk: summary(order, requests=requests,
        policy=next(iter(order.settlement_policies.all()), None) or SettlementPolicy(
            ledger_id=order.ledger_id, purchase_order=order)) for order in orders}
    for task in tasks:
        task._read_financial_checks = []
        if task.pk not in ready:
            continue
        own_orders = orders_by_task[task.pk]
        own_order_ids = {order.pk for order in own_orders}
        own_expenses = [expense for expense in expenses if any(row.task_id == task.pk or
            row.purchase_order_id in own_order_ids for row in expense.allocations.all()) or any(row.task_product.task_id == task.pk for row in expense.beneficiaries.all())]
        result = financial_completion({"orders": own_orders, "flow": flows[task.pk], "expenses": own_expenses,
            "invoices": invoices, "requests": requests, "advances": [row for row in advances if row.purchase_order_id in own_order_ids or row.expense_id in {expense.pk for expense in own_expenses}],
            "summaries": [summaries[order.pk] for order in own_orders]})
        task._read_financial_checks = [{"label": label, "done": result[key]} for key, label in [
            ("invoice", "货款与辅费发票"), ("payment", "货款与辅费付款")]]
