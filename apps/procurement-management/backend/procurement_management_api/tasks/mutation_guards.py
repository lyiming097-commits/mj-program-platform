"""Keep confirmed task records immutable through every settlement entry point."""
from django.db.models import Q, F

from ..shared.errors import require
from .models import ProcurementTask, TaskArchive, TaskFlowState


def settlement_tasks(*, order=None, expense=None, invoice=None, request=None):
    from ..purchases.models import PurchaseOrder
    from ..settlement.models import PurchaseExpense

    orders, expenses = set(), set()
    if order:
        orders.add(order.pk)
    if expense:
        expenses.add(expense.pk)
    if invoice:
        orders.update(invoice.allocations.exclude(purchase_order=None).values_list("purchase_order_id", flat=True))
        expenses.update(invoice.allocations.exclude(expense=None).values_list("expense_id", flat=True))
    if request:
        if request.purchase_order_id:
            orders.add(request.purchase_order_id)
        if request.expense_id:
            expenses.add(request.expense_id)
        orders.update(request.lines.exclude(purchase_order=None).values_list("purchase_order_id", flat=True))
        expenses.update(request.lines.exclude(expense=None).values_list("expense_id", flat=True))
        orders.update(request.lines.exclude(employee_advance=None).values_list('employee_advance__purchase_order_id', flat=True))
        expenses.update(request.lines.exclude(employee_advance=None).values_list('employee_advance__expense_id', flat=True))
    expense_rows = PurchaseExpense.objects.filter(pk__in=expenses)
    orders.update(expense_rows.values_list("allocations__purchase_order_id", flat=True))
    return ProcurementTask.objects.filter(
        Q(pk__in=PurchaseOrder.objects.filter(pk__in=orders).values("allocations__task_id"))
        | Q(pk__in=expense_rows.values("allocations__task_id"))
        | Q(pk__in=expense_rows.values('beneficiaries__task_product__task_id'))
        | Q(pk__in=expense_rows.filter(cost_versions__version=F('cost_version')).values('cost_versions__lines__task_product__task_id'))
    ).distinct()


def require_mutable_state(*, task):
    """Read-only eligibility check; mutations must use require_mutable in a transaction."""
    _require_mutable_state([task.pk])


def require_mutable(*, task=None, expense_edit=False, **targets):
    query = ProcurementTask.objects.filter(pk=task.pk) if task else settlement_tasks(**targets)
    ids = list(query.values_list("pk", flat=True))
    # Serialize with task-flow commands and archive confirmation, also when the
    # caller came from a global ledger or an attachment endpoint.
    list(ProcurementTask.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("pk"))
    _require_mutable_state(ids, expense_edit=expense_edit)


def _require_mutable_state(ids, *, expense_edit=False):
    from ..warehouse_sync.reservations.guards import require_idle
    for ident in ids:
        require_idle(ident)
    require(not TaskArchive.objects.filter(task_id__in=ids, status="completed").exists(),
            "已归档任务不可修改", code="ARCHIVE_IMMUTABLE", status=409)
    if expense_edit:
        require(not TaskFlowState.objects.filter(task_id__in=ids, expense_confirmed_at__isnull=False).exists(),
                "辅费已确认，请先重新登记", code="EXPENSE_REGISTRATION_CONFIRMED", status=409)
