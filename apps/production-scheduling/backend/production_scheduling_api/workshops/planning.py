"""Task dates and read-only production time statistics, independent of resources."""
from datetime import date, datetime, time
from decimal import Decimal
from django.utils import timezone
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import check_version, touch
from ..audit.services import log
from .task_services import require_execution, readable_tasks, invalidate
from .process_catalog import definitions
from .process_models import MaterialProcessRoute
from .process_routes import positive


def unit_hours(task, *, catalog=None):
    if task.scheduling_mode == 'operation':
        steps = [step for step in task.execution_steps.all() if step.position >= task.rework_start]
        values = [step.unit_hours or (step.estimate_hours if step.estimate_cycle == task.cycle else None)
            for step in steps]
        if not steps or any(value is None for value in values):
            return None, 'missing'
        origin = 'estimate' if any(step.unit_hours is None for step in steps) else 'standard'
        return sum(values, Decimal(0)), origin
    if not task.item_code:
        return None, "missing"
    route = MaterialProcessRoute.objects.filter(item__code=task.item_code, item__unit=task.unit,
        item__enabled=True, unit=task.unit, enabled=True).prefetch_related('steps').first()
    catalog = definitions() if catalog is None else catalog
    steps = [step for step in route.steps.all()
        if step.process_code in catalog and catalog[step.process_code].workshop_id == task.workshop_id] if route else []
    values = [positive(step.piece_work_hours) or positive(step.timed_work_hours) for step in steps]
    if not values or any(value is None for value in values):
        return None, 'missing'
    return sum(values, Decimal(0)), 'standard'


def plan_time(task, key):
    value = task.plan_details.get(key)
    if not value:
        return None
    clock = time.min if key == 'plannedStart' else time.max
    return timezone.make_aware(datetime.combine(date.fromisoformat(value), clock)).isoformat()


def statistics(task, *, catalog=None):
    hours, origin = unit_hours(task, catalog=catalog)
    total = task.quantity * hours if hours else None
    reports = [x for x in task.reports.all() if x.cycle == task.cycle]
    actual_start = min((x.occurred_at or x.created_at for x in reports), default=None)
    actual_end = max((x.occurred_at or x.created_at for x in reports), default=None) if task.status in ('done', 'handed_off') else None
    return {'unitHours': str(hours) if hours else None, 'hoursSource': origin,
        'totalHours': str(total) if total else None,
        'processingDays': str(total / task.workshop.daily_hours) if total and task.workshop.daily_hours else None,
        'otherProcessDays': str(task.workshop.continuation_days) if task.workshop.code != 'assembly' else '0',
        'plannedStart': plan_time(task, 'plannedStart'), 'plannedEnd': plan_time(task, 'plannedEnd'),
        'actualStart': actual_start.isoformat() if actual_start else None,
        'actualEnd': actual_end.isoformat() if actual_end else None,
        'actualDays': str(Decimal(str((actual_end - actual_start).total_seconds())) / 86400) if actual_end and actual_start else None}


def context(ctx, task):
    from .queries import summary, configuration
    from .route_execution import conversion_block_reason, conversion_context
    catalog = definitions()
    peers = readable_tasks(ctx).filter(procurement_task=task.procurement_task, workshop=task.workshop).select_related('workshop', 'procurement_task')
    reason = conversion_block_reason(task)
    result = {'taskId': str(task.pk), 'version': str(task.row_version),
        'tasks': [{**summary(x), 'statistics': statistics(x, catalog=catalog)} for x in peers],
        'configuration': configuration(task.workshop, ctx), 'statistics': statistics(task, catalog=catalog),
        'plan': task.plan_details, 'canConvert': not reason, 'conversionBlockedReason': reason}
    if not reason:
        result['conversion'] = conversion_context(task)
    return result


def save_plan(ctx, task, data):
    require_execution(ctx, task)
    check_version(task, data['expectedVersion'])
    require(task.status not in ('done', 'handed_off'), '已完成任务不能修改计划')
    start = data.get('plannedStart', task.plan_details.get('plannedStart'))
    end = data.get('plannedEnd', task.plan_details.get('plannedEnd'))
    start = date.fromisoformat(start) if isinstance(start, str) else start
    end = date.fromisoformat(end) if isinstance(end, str) else end
    require(not start or not end or end >= start, '计划结束不得早于开始')
    task.plan_details = {**task.plan_details, 'plannedStart': start.isoformat() if start else None,
        'plannedEnd': end.isoformat() if end else None,
        'manualStart': bool(start), 'manualEnd': bool(end)}
    if task.status in ('pending', 'scheduled'):
        task.status = 'scheduled' if start and end else 'pending'
    touch(task, ctx)
    invalidate(ctx, task)
    from ..production_bridge.execution import emit
    emit(task, ctx)
    log(ctx, task, 'save_plan')
    return record(task)
