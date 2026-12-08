from decimal import Decimal
from django.db.models import Max
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..production.models import ProductionOrder, ProductionLine
from ..tasks.models import ProductionSource
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..shared.serializers import record
from ..audit.services import log
from .models import Workshop, WorkshopTask, ProductionAllocation


def readable_tasks(ctx):
    return WorkshopTask.objects.filter(procurement_task__in=visible_tasks(ctx)).exclude(status='cancelled')


def require_execution(ctx, task):
    from ..production_bridge.models import ProductionIntegratedExecution
    integrated=ProductionIntegratedExecution.objects.select_related('batch').filter(task=task).first()
    require(not integrated or integrated.batch.status=='active', '该批次正在撤销或已撤销，不能办理', code='BATCH_CANCELLING', status=409)
    ProductionSource.objects.select_for_update().get(pk=task.procurement_task_id)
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
    from ..master_tasks.worker import mark_tasks
    mark_tasks([task.pk])
    source = ProductionSource.objects.get(pk=task.procurement_task_id)
    touch(source, ctx)


def next_sequence(workshop):
    last = workshop.tasks.aggregate(last=Max("sequence"))["last"]
    return last + 1 if last is not None else 0


def issue(ctx, order, data):
    ProductionSource.objects.select_for_update().get(pk=order.task_id)
    order = ProductionOrder.objects.select_for_update().get(pk=order.pk)
    require(visible_tasks(ctx).filter(pk=order.task_id).exists(), "任务不存在或无权访问", status=404)
    require_task_writer(ctx, order.task)
    from ..tasks.mutation_guards import require_mutable
    require_mutable(task=order.task)
    check_version(order, data["expectedVersion"])
    require(order.status == "draft" and not order.external_revision, "仅无外部进度的生产草稿可以下达", code="EXECUTION_LOCKED", status=409)
    from .route_execution import issue as issue_route
    return issue_route(ctx, order, data)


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


def reorder(ctx, workshop, data):
    ctx.require_business()
    check_version(workshop, data["expectedVersion"])
    ids = data.get("taskIds")
    if ids is None:
        order_ids = data["orderIds"]
        require(len(order_ids) == len(set(order_ids)), "订单重复")
        grouped = {pk: list(readable_tasks(ctx).filter(workshop=workshop, procurement_task_id=pk).order_by('sequence', 'id').values_list('pk', flat=True)) for pk in order_ids}
        require(all(grouped.values()), "订单不存在或无权访问", status=404)
        ids = [pk for order in order_ids for pk in grouped[order]]
    require(len(ids) == len(set(ids)), "任务重复")
    rows = {x.pk: x for x in readable_tasks(ctx).filter(workshop=workshop, pk__in=ids)}
    require(len(rows) == len(ids), "排序包含不存在或无权访问的任务", status=404)
    # Reorder only the selected rows within their existing slots. A later page
    # or filtered subset must not jump ahead of every unselected task.
    slots = sorted(task.sequence for task in rows.values())
    for index, pk in enumerate(ids):
        task = rows[pk]
        require_execution(ctx, task)
        task.sequence = slots[index]
        touch(task, ctx)
    touch(workshop, ctx)
    log(ctx, workshop, "reorder", {"taskIds": ids})
    return record(workshop)
