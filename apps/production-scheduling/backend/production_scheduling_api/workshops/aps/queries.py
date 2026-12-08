"""Bounded task projections and batched shared-capacity facts."""
from datetime import timedelta
from decimal import Decimal
from django.db.models import Q, Exists, OuterRef, Prefetch, Subquery
from django.utils import timezone
from ...access.permissions import visible_tasks
from ...shared.errors import require
from ...shared.services import signature
from ..models import WorkshopTask, ProductionReport, Workshop
from ..feeding_models import ProductionFeedingTaskLine
from ..process_models import WorkshopExecutionStep, MaterialProcessRoute, MaterialProcessStep, ProcessDefinition
from .models import APSResource, APSCalendarDay, APSTransfer, APSTaskPolicy, APSDailyLoad, APSPlan
from . import policy

from ..configuration import NAMES as CODES
ZERO = Decimal(0)


def text_number(value):
    return format(value.quantize(Decimal('.000001')), 'f') if value is not None else None


def dates(start, end):
    for index in range((end - start).days + 1):
        yield start + timedelta(days=index)


def window(data):
    start = data.get('start') or timezone.localdate()
    end = data.get('end') or start + timedelta(days=13)
    require(start <= end and (end-start).days < 366, '查询日期范围应为 1 至 366 天')
    return start, end


def base(ctx):
    ctx.require_business()
    return WorkshopTask.objects.filter(procurement_task__in=visible_tasks(ctx)).exclude(status='cancelled')


def selected(ctx, data):
    query = base(ctx)
    if data.get('masterTaskId'):
        query = query.filter(master_link__master_id=data['masterTaskId'], master_link__master__active=True)
    if data.get('_excludeIds'):
        query = query.exclude(pk__in=data['_excludeIds'])
    if data.get('workshop'):
        workshop = Q(workshop__code=data['workshop'])
        # Calendar location may restore a link that predates the shop selector.
        # Include only the authorized focus; it never contributes to this shop's counts.
        if data.get('_calendarFocus'):
            workshop |= Q(pk=data['_calendarFocus'])
        query = query.filter(workshop)
    if data.get('q'):
        q = data['q']
        from ..production_sheets.models import ProductionSheetExecution
        documents = ProductionSheetExecution.objects.filter(task_id=OuterRef('pk'),
            line__sheet__issued_at__isnull=False).filter(
            Q(line__sheet__number__icontains=q) | Q(line__production_number__icontains=q))
        query = query.filter(Q(item_name__icontains=q) | Q(item_code__icontains=q) |
                             Q(procurement_task__number__icontains=q) | Q(procurement_task__title__icontains=q) |
                             Q(production_line__order__number__icontains=q) |
                             Q(assembly_line__production_number__icontains=q) |
                             Q(assembly_line__sheet__number__icontains=q) | Exists(documents))
    if data.get('state') == 'unscheduled':
        query = query.filter(Q(plan_details__plannedStart__isnull=True) | Q(plan_details__plannedEnd__isnull=True) |
                             Q(plan_details__plannedStart=None) | Q(plan_details__plannedEnd=None)).exclude(status__in=['done', 'handed_off', 'running'])
    elif data.get('state') == 'scheduled':
        query = query.filter(status='scheduled')
    elif data.get('state') == 'running':
        query = query.filter(status='running')
    elif data.get('state') == 'done':
        query = query.filter(status__in=['done', 'handed_off'])
    return query


def prepared(query):
    return query.select_related('workshop', 'ledger', 'procurement_task', 'aps_policy').prefetch_related(
        Prefetch('execution_steps', queryset=WorkshopExecutionStep.objects.order_by('position')),
        Prefetch('aps_loads', queryset=APSDailyLoad.objects.order_by('date')),
        Prefetch('feeding_lines', queryset=ProductionFeedingTaskLine.objects.select_related('plan__owner')),
    ).annotate(aps_started=Exists(ProductionReport.objects.filter(task_id=OuterRef('pk'), cycle=OuterRef('cycle'))))


def legacy_routes(tasks):
    codes = {x.item_code for x in tasks if x.scheduling_mode != 'operation'}
    result = {}
    if codes:
        step_query = MaterialProcessStep.objects.annotate(_workshop_code=Subquery(
            ProcessDefinition.objects.filter(code=OuterRef('process_code')).values('workshop__code')[:1]))
        for route in MaterialProcessRoute.objects.filter(item__code__in=codes, item__enabled=True, enabled=True).select_related('item').prefetch_related(Prefetch('steps', queryset=step_query)):
            result[(route.item.code, route.unit)] = list(route.steps.all())
    return result


def remaining(task, routes):
    if task.status in ('done', 'handed_off'):
        return ZERO
    if task.scheduling_mode == 'operation':
        steps = [x for x in task.execution_steps.all() if x.position >= task.rework_start]
        values = []
        for step in steps:
            done = Decimal(str(task.operation_totals[step.position])) if step.position < len(task.operation_totals) else ZERO
            left = max(ZERO, task.quantity - done)
            hours = step.unit_hours if step.unit_hours is not None else step.estimate_hours if step.estimate_cycle == task.cycle else None
            if left and hours is None:
                return None
            values.append(left * (hours or ZERO))
        return sum(values, ZERO) if steps else None
    steps = [x for x in routes.get((task.item_code, task.unit), []) if getattr(x, '_workshop_code', None) == task.workshop.code]
    if not steps:
        return None
    total = ZERO
    for index, step in enumerate(steps):
        hours = step.piece_work_hours or step.timed_work_hours
        done = Decimal(str(task.operation_totals[index])) if index < len(task.operation_totals) else ZERO
        left = max(ZERO, task.quantity - done)
        if left and hours is None:
            return None
        total += left * (hours or ZERO)
    return total


def task_signature(task):
    return signature([task.plan_details.get('plannedStart'), task.plan_details.get('plannedEnd'), task.cycle, task.operation_totals, task.quantity])


def row(task, routes):
    policy = getattr(task, 'aps_policy', None)
    start, end = (task.plan_details.get(key) for key in ('plannedStart', 'plannedEnd'))
    hours = remaining(task, routes)
    actual = 'done' if task.status in ('done', 'handed_off') else 'running' if task.aps_started or task.status == 'running' else 'pending'
    from .task_list import projection
    projected = projection(task, hours)
    return {'id': str(task.pk), 'version': str(task.row_version), 'ledgerId': str(task.ledger_id), 'ledgerName': task.ledger.name,
            'orderNumber': task.procurement_task.title if task.plan_details.get('integrationBatchId') else task.procurement_task.number, 'procurementTaskId': str(task.procurement_task_id),
            'name': task.item_name, 'code': task.item_code, 'quantity': str(task.quantity), 'unit': task.unit,
            'workshop': task.workshop.code, 'workshopName': CODES[task.workshop.code],
            'start': start, 'end': end, 'due': task.required_date.isoformat() if task.required_date else None,
            'remainingHours': text_number(hours), 'executionState': actual,
            'scheduleState': 'full' if start and end else 'partial' if start or end else 'none',
            'priority': policy.priority if policy else 0, 'locked': policy.locked if policy else False,
            'predecessorId': str(task.predecessor_id) if task.predecessor_id else None, **projected}


def task_page(ctx, data):
    query = selected(ctx, data).order_by('sequence', 'id')
    total = query.count()
    size = data['pageSize']
    pages = max(1, (total + size - 1)//size)
    page = min(data['page'], pages)
    tasks = list(prepared(query[(page-1)*size:page*size]))
    routes = legacy_routes(tasks)
    return {'items': [row(x, routes) for x in tasks], 'total': total, 'page': page, 'pageSize': size, 'totalPages': pages}


def baseline(ctx):
    # Includes legacy edits, reports, newly issued tasks, archive/source changes,
    # policies, calendars and route changes; no invasive hooks in legacy commands.
    return signature({
        'tasks': list(base(ctx).order_by('id').values_list('id', 'row_version', 'procurement_task__row_version', 'procurement_task__status', 'plan_details__materialReadyDate')),
        'resources': list(APSResource.objects.order_by('id').values()),
        'days': list(APSCalendarDay.objects.order_by('id').values()),
        'transfers': list(APSTransfer.objects.order_by('id').values()),
        'policies': list(APSTaskPolicy.objects.order_by('id').values()),
        'routes': list(MaterialProcessRoute.objects.order_by('id').values_list('id', 'row_version')),
        'steps': list(WorkshopExecutionStep.objects.order_by('id').values_list('id', 'row_version')),
    })


def resource_row(x):
    return {'id': str(x.pk), 'version': str(x.row_version), 'code': x.code, 'name': x.name,
            'confirmed': x.confirmed, 'staff': x.staff, 'dailyHours': str(x.daily_hours), 'weekdays': x.weekdays}


def resources():
    return [resource_row(x) for x in APSResource.objects.order_by('code')]


def context(ctx):
    ctx.require_business()
    return {'resources': resources(), 'ledgers': [],
            'scheduling': policy.capabilities(),
            'canOverride': False,  # Deprecated response key; publication has no risk approval.
            'legacyConfigurations': list(Workshop.objects.values('code', 'staff', 'daily_hours'))}


class CapacityFacts:
    def __init__(self, start, end):
        self.start, self.end = start, end
        self.resources = {x.code: x for x in APSResource.objects.all()}
        self.ids = {str(x.pk): x.code for x in self.resources.values()}
        self.overrides = {(x.resource_id, x.date): x for x in APSCalendarDay.objects.filter(date__range=(start, end))}
        self.transfers = list(APSTransfer.objects.filter(cancelled=False, start__lte=end, end__gte=start))

    def day(self, code, date):
        resource = self.resources[code]
        override = self.overrides.get((resource.pk, date))
        if override:
            return override.staff, override.daily_hours
        return (resource.staff, resource.daily_hours) if date.weekday() in resource.weekdays else (0, ZERO)

    def available(self, code, date):
        staff, hours = self.day(code, date)
        value = staff * hours
        for transfer in self.transfers:
            if transfer.start <= date <= transfer.end:
                amount = transfer.staff * transfer.daily_hours
                if self.ids[str(transfer.source_id)] == code:
                    value -= amount
                if self.ids[str(transfer.target_id)] == code:
                    value += amount
        return value


def distribute(task, demand, facts, start, end, explicit=None):
    """Remaining demand only; overdue work is visible today, never silently lost."""
    if demand is None or not demand or not start or not end:
        return {}
    today = timezone.localdate()
    start, end = max(start, today), max(end, today)
    if explicit:
        values = {d: Decimal(str(h)) for d, h in explicit.items() if d >= today.isoformat() and Decimal(str(h)) > 0}
        total = sum(values.values(), ZERO)
        if total:
            return {d: demand * h / total for d, h in values.items()}
    workdays = [d for d in dates(start, end) if facts.start <= d <= facts.end and facts.day(task.workshop.code, d)[1] > 0]
    # The caller builds facts for the complete planned interval, not just viewport.
    if not workdays:
        return {start.isoformat(): demand}
    each = demand / len(workdays)
    result = {d.isoformat(): each for d in workdays}
    result[workdays[-1].isoformat()] += demand - sum(result.values(), ZERO)
    return result


def loads(ctx, start, end, plan=None, selected_ids=None):
    # Only active dated tasks and draft targets; batch related steps/routes/load rows.
    query = base(ctx).exclude(status__in=['done', 'handed_off']).filter(
        Q(plan_details__plannedStart__isnull=False) | Q(pk__in=list(plan.items.values_list('task_id', flat=True)) if plan else []))
    tasks = list(prepared(query))
    routes = legacy_routes(tasks)
    overrides = {x.task_id: x for x in plan.items.all()} if plan else {}
    ends, starts = [end], [start]
    for task in tasks:
        item = overrides.get(task.pk)
        for value, target in [(item.start if item else task.plan_details.get('plannedStart'), starts), (item.end if item else task.plan_details.get('plannedEnd'), ends)]:
            if value:
                from datetime import date
                target.append(date.fromisoformat(value) if isinstance(value, str) else value)
    full_start, full_end = max(min(starts), timezone.localdate()), max(ends + [timezone.localdate()])
    facts = CapacityFacts(min(start, full_start), full_end)
    totals, scoped, unknown = {}, {}, {}
    for task in tasks:
        item = overrides.get(task.pk)
        a, b = (item.start, item.end) if item else (task.plan_details.get('plannedStart'), task.plan_details.get('plannedEnd'))
        from datetime import date
        a, b = (date.fromisoformat(x) if isinstance(x, str) else x for x in (a, b))
        demand = remaining(task, routes)
        if not a or not b:
            continue
        if demand is None:
            for day in dates(max(a, start), min(max(b, timezone.localdate()), end)):
                key = (task.workshop.code, day.isoformat())
                unknown[key] = unknown.get(key, 0) + 1
            continue
        saved = {x.date.isoformat(): str(x.hours) for x in task.aps_loads.all() if x.source_signature == task_signature(task)}
        distribution = distribute(task, demand, facts, a, b, item.daily_load if item else saved)
        for day, hours in distribution.items():
            if start.isoformat() <= day <= end.isoformat():
                key = (task.workshop.code, day)
                totals[key] = totals.get(key, ZERO) + hours
                if selected_ids is None or task.pk in selected_ids:
                    scoped[key] = scoped.get(key, ZERO) + hours
    rows = []
    for code in CODES:
        for day in dates(start, end):
            key = (code, day.isoformat())
            available, used = facts.available(code, day), totals.get(key, ZERO)
            rows.append({'workshop': code, 'date': day.isoformat(), 'available': text_number(available), 'used': text_number(used),
                         'selected': text_number(scoped.get(key, ZERO)), 'unknown': unknown.get(key, 0),
                         'overloaded': facts.resources[code].confirmed and used > available, 'confirmed': facts.resources[code].confirmed,
                         'isWorkingDay': facts.day(code, day)[1] > 0,
                         'calendarSource': 'override' if (facts.resources[code].pk, day) in facts.overrides else 'base',
                         'hasTransfer': any(x.start <= day <= x.end and facts.resources[code].pk in (x.source_id, x.target_id) for x in facts.transfers)})
    return rows, facts
