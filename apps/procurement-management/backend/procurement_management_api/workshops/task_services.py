from decimal import Decimal
from django.db.models import Max
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..production.models import ProductionOrder, ProductionLine
from ..tasks.models import ProcurementTask
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..shared.serializers import record
from ..audit.services import log
from .models import Workshop, WorkshopTask, ProductionAllocation


def readable_tasks(ctx):
    from ..access.reserve_scope import linked_records
    return linked_records(ctx, WorkshopTask.objects.filter(procurement_task__in=visible_tasks(ctx)),
        task_path='procurement_task_id', product_path='allocations__task_product').exclude(status='cancelled')


def require_execution(ctx, task):
    from ..task_handoff.models import LegacyProductionGrant
    require(LegacyProductionGrant.objects.filter(task=task).exists(), "采购不再办理生产执行，请进入生产排程", code="PRODUCTION_EXECUTION_MOVED", status=410)
    require(not task.external_batch_id, "此任务由生产排程办理，采购仅查看进度", code="EXTERNAL_EXECUTION_READ_ONLY", status=409)
    ProcurementTask.objects.select_for_update().get(pk=task.procurement_task_id)
    from ..tasks.mutation_guards import require_mutable
    require_mutable(task=task.procurement_task)
    ctx.require_business()
    require(readable_tasks(ctx).filter(pk=task.pk).exists(), "任务不存在或无权访问", status=404)
    require_task_writer(ctx, task.procurement_task)


def task_for(ctx, pk):
    task = readable_tasks(ctx).select_related("workshop", "procurement_task", "production_line__order", "assembly_line__target").filter(pk=pk).first()
    require(task, "任务不存在或无权访问", status=404)
    return task


def invalidate(ctx, task):
    source = ProcurementTask.objects.get(pk=task.procurement_task_id)
    touch(source, ctx)


def next_sequence(workshop):
    last = workshop.tasks.aggregate(last=Max("sequence"))["last"]
    return last + 1 if last is not None else 0



def project_production(ctx, task):
    """Cross-workshop executions express a pipeline, never a sum of output."""
    if not task.production_line_id:
        return
    order = ProductionOrder.objects.select_for_update().get(pk=task.production_line.order_id)
    require(order.progress_authority == "local", "外部生产快照不能被本地执行覆盖", status=409)
    for line in order.lines.all():
        rows = list(line.workshop_tasks.exclude(status="cancelled"))
        from ..production.progress import quantities
        line.completed_quantity = quantities(line, rows)[0]
        require(line.completed_quantity >= line.qualified_quantity, "返工不能冲销已合格入库数量", status=409)
        touch(line, ctx)
    order.status = "completed" if all(x.completed_quantity >= x.quantity for x in order.lines.all()) else "running"
    touch(order, ctx)
