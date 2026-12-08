"""Business read scopes; approvals and writes retain their separate checks."""
from ..tasks.models import ProcurementTask
from ..demands.models import DemandDocument
from ..purchases.models import PurchaseOrder


def visible_tasks(ctx):
    from .reserve_scope import tasks
    return tasks(ctx, ProcurementTask.objects.all())


def visible_demands(ctx):
    from .reserve_scope import demands
    return demands(ctx, DemandDocument.objects.all())


def visible_purchases(ctx):
    from django.db.models import Q
    rows = PurchaseOrder.objects.all() if ctx.can_use_business else PurchaseOrder.objects.none()
    if ctx.can_view_all_reserves:
        return rows
    from .reserve_scope import stock_tasks
    stock_orders = PurchaseOrder.objects.filter(allocations__task_id__in=stock_tasks()).values('pk')
    return rows.filter((~Q(purpose='stock') & ~Q(document_origin='pre_purchase') & ~Q(pk__in=stock_orders)) |
                       Q(buyer_user_id=ctx.user_id))


def task_purchases(ctx, task):
    from .reserve_scope import product_ids
    from ..purchases.models import PurchaseAllocation
    allocations = PurchaseAllocation.objects.filter(task=task)
    allowed = product_ids(ctx, task)
    rows = visible_purchases(ctx)
    if allowed is None:
        return rows.filter(pk__in=allocations.values("order_id"))
    return rows.filter(pk__in=allocations.filter(task_product_id__in=allowed).values("order_id")).exclude(
        pk__in=allocations.exclude(task_product_id__in=allowed).values("order_id"))


def require_task_writer(ctx, task):
    ctx.require_business()
    from ..shared.errors import require
    require(task.ledger.enabled, "账套已停用，不能办理业务", code="LEDGER_DISABLED", status=409)
    from ..warehouse_sync.reservations.guards import require_idle
    require_idle(task.pk)


def require_purchase_writer(ctx, order):
    ctx.require_business()
    from ..shared.errors import require
    require(order.ledger.enabled, "账套已停用，不能办理业务", code="LEDGER_DISABLED", status=409)
    from ..warehouse_sync.reservations.guards import require_idle
    for task_id in order.allocations.values_list('task_id', flat=True).distinct():
        if task_id:
            require_idle(task_id)
