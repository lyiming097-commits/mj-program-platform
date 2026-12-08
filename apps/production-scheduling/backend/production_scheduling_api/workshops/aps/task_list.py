"""Task-list facts, draft projection and page hydration.

Only scalar planning facts are scanned for global derived filters/metrics. Full
execution objects, attachments and source details are hydrated for the page only.
All reads run in the caller's repeatable-read transaction. No cross-request cache.
"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS
from django.db.models import Exists, OuterRef
from django.utils import timezone
from ..models import ProductionReport
from ..process_models import WorkshopExecutionStep
from ..feeding_models import ProductionFeedingTaskLine, ProductionFeedingPlan
from . import queries as q


class Rows(list):
    def all(self):
        return self


def material(task):
    if task.status in ('done', 'handed_off'):
        return '已完成', ''
    plan_details = getattr(task, 'plan_details', {})
    if plan_details.get('preparationPending'):
        return '工艺／耗料工序待补齐', 'material'
    external = plan_details.get('integrationMaterial')
    if plan_details.get('integrationBatchId'):
        return ('材料已齐', '') if external and external.get('state') in ('ready','not_required') else ('待料／待核对', 'material')
    lines = list(task.feeding_lines.all())
    if lines:
        from ..material_readiness import _consumed
        checked = [(line, _consumed(line)) for line in lines if line.quantity > 0]
        if any(error for _, (_, error) in checked):
            return '材料待核对', 'material'
        if any(amount < line.quantity for line, (amount, _) in checked):
            return '实领未齐', 'shortage'
        return '直接投料已实领', ''
    if task.assembly_line_id:
        return '装配齐料待核对', 'material'
    # No warehouse evidence is not evidence of a confirmed shortage.
    return '待办理时核对', ''


def projection(task, remaining, draft=None):
    policy = getattr(task, 'aps_policy', None)
    live = {'start': task.plan_details.get('plannedStart'), 'end': task.plan_details.get('plannedEnd'),
            'priority': policy.priority if policy else 0, 'locked': policy.locked if policy else False}
    values = dict(live)
    if draft is not None:
        values.update({k: (draft[k].isoformat() if draft[k] else None) for k in ('start', 'end')})
        values.update(priority=draft['priority'], locked=draft['locked'])
    actual = 'done' if task.status in ('done', 'handed_off') else 'running' if task.aps_started or task.status == 'running' else 'pending'
    material_state, material_risk = material(task)
    today = timezone.localdate()
    details = []
    if remaining is None:
        details.append({'code': 'hours', 'label': '缺少工时'})
    if material_risk:
        details.append({'code': material_risk, 'label': material_state})
    end = date.fromisoformat(values['end']) if values['end'] else None
    if actual != 'done' and end and end < today:
        details.append({'code': 'overdue', 'label': f'逾期 {(today-end).days} 天'})
    if end and task.required_date and end > task.required_date:
        details.append({'code': 'delivery', 'label': f'超交期 {(end-task.required_date).days} 天'})
    ready_date = task.plan_details.get('materialReadyDate')
    if ready_date and values['start'] and values['start'] < ready_date:
        details.append({'code':'material','label':'计划早于预计齐料日'})
    reason = '任务已完成' if actual == 'done' else '任务已开工' if actual == 'running' else '任务已锁定' if live['locked'] else ''
    return {**values, 'executionState': actual, 'preparationPending': bool(task.plan_details.get('preparationPending')),
            'scheduleState': 'full' if values['start'] and values['end'] else 'partial' if values['start'] or values['end'] else 'none',
            'remainingHours': q.text_number(remaining), 'completedQuantity': str(task.completed_quantity),
            'materialState': material_state, 'riskDetails': details, 'risks': [r['label'] for r in details],
            'draftChanges': [k for k in values if values[k] != live[k]] if draft is not None else [],
            'effectivePlan': live, 'inDraft': draft is not None, 'draftChanged': draft is not None and values != live,
            'canSchedule': not reason, 'scheduleBlockedReason': reason}


def facts(ctx, data, plan=None, *, task_ids=None):
    query = q.selected(ctx, {**data, 'state': ''})
    if task_ids is not None:
        query = query.filter(pk__in=task_ids)
    if data.get('dueStart'):
        query = query.filter(required_date__gte=data['dueStart'])
    if data.get('dueEnd'):
        query = query.filter(required_date__lte=data['dueEnd'])
    values = list(query.annotate(aps_started=Exists(ProductionReport.objects.filter(
        task_id=OuterRef('pk'), cycle=OuterRef('cycle')))).values(
        'id', 'status', 'quantity', 'completed_quantity', 'scheduling_mode', 'operation_totals', 'cycle', 'rework_start',
        'item_code', 'unit', 'workshop__code', 'required_date', 'assembly_line_id', 'plan_details', 'sequence',
        'procurement_task_id', 'procurement_task__number', 'procurement_task__title', 'aps_policy__priority', 'aps_policy__locked', 'aps_started'))
    if not values:
        return []
    ids = [x['id'] for x in values]
    steps, feeding = defaultdict(Rows), defaultdict(Rows)
    for x in WorkshopExecutionStep.objects.filter(task_id__in=ids).order_by('position').values(
            'task_id', 'position', 'unit_hours', 'estimate_hours', 'estimate_cycle'):
        steps[x.pop('task_id')].append(NS(**x))
    lines = list(ProductionFeedingTaskLine.objects.filter(task_id__in=ids).values('id', 'task_id', 'plan_id', 'quantity'))
    plans = {x['id']: NS(source_signature=x['source_signature'], owner=NS(
        source_signature=x['owner__source_signature'], facts=x['owner__facts']))
        for x in ProductionFeedingPlan.objects.filter(id__in={x['plan_id'] for x in lines}).values(
            'id', 'source_signature', 'owner__source_signature', 'owner__facts')}
    for x in lines:
        feeding[x['task_id']].append(NS(pk=x['id'], task_id=x['task_id'], quantity=x['quantity'], plan=plans[x['plan_id']]))
    tasks = []
    for x in values:
        x['pk'] = x['id']
        x['workshop'] = NS(code=x.pop('workshop__code'))
        x['aps_policy'] = NS(priority=x.pop('aps_policy__priority') or 0, locked=x.pop('aps_policy__locked') or False)
        x['execution_steps'], x['feeding_lines'] = steps[x['id']], feeding[x['id']]
        tasks.append(NS(**x))
    routes = q.legacy_routes(tasks)
    overlays = {x['task_id']: x for x in plan.items.values('task_id', 'start', 'end', 'priority', 'locked')} if plan else {}
    result = []
    for task in tasks:
        item = projection(task, q.remaining(task, routes), overlays.get(task.pk))
        item.update(id=str(task.pk), workshop=task.workshop.code, sequence=task.sequence, due=task.required_date.isoformat() if task.required_date else None,
                    orderId=str(task.procurement_task_id), orderNumber=getattr(task,'procurement_task__title') if task.plan_details.get('integrationBatchId') else getattr(task, 'procurement_task__number'))
        result.append(item)
    return result


def matches(item, data):
    for key in ('scheduleState', 'executionState'):
        if data.get(key) and data[key] != item[key]:
            return False
    if data.get('priority', '') != '' and int(data['priority']) != item['priority']:
        return False
    if data.get('locked', '') != '' and (data['locked'] == 'true') != item['locked']:
        return False
    risks = {r['code'] for r in item['riskDetails']}
    if data.get('risk') and not (risks if data['risk'] == 'any' else data['risk'] in risks):
        return False
    # Old URLs remain readable; new controls use the independent state fields.
    state = data.get('state')
    if state == 'unscheduled' and not (item['scheduleState'] != 'full' and item['executionState'] == 'pending'):
        return False
    if state == 'scheduled' and item['scheduleState'] != 'full':
        return False
    if state in ('running', 'done') and item['executionState'] != state:
        return False
    return True


def metric_matches(item, metric):
    return (not metric or (metric == 'unscheduled' and item['scheduleState'] != 'full') or
            (metric == 'running' and item['executionState'] == 'running') or (metric == 'risk' and bool(item['risks'])))


def ordered(rows, data):
    # Null dates/hours always sort last; UUID is the final stable key.
    rows.sort(key=lambda x: x['id'])
    kind = data.get('sort', 'sequence')
    if kind == 'calendar':
        rows.sort(key=lambda x: (-x['priority'], x['due'] is None, x['due'] or '', x['sequence'], x['id']))
    elif kind == 'priority':
        rows.sort(key=lambda x: -x['priority'])
    elif kind in ('hours', '-hours'):
        rows.sort(key=lambda x: Decimal(x['remainingHours'] or 0), reverse=kind.startswith('-'))
        rows.sort(key=lambda x: x['remainingHours'] is None)
    elif kind in ('due', '-due'):
        rows.sort(key=lambda x: x['due'] or '', reverse=kind.startswith('-'))
        rows.sort(key=lambda x: x['due'] is None)
    else:
        rows.sort(key=lambda x: x['sequence'])
    if data.get('group') == 'order':
        rows.sort(key=lambda x: (x['orderNumber'], x['orderId']))
    return rows


def hydrate(ctx, rows):
    tasks = list(q.prepared(q.base(ctx).filter(pk__in=[x['id'] for x in rows])))
    routes = q.legacy_routes(tasks)
    by_id = {str(x.pk): q.row(x, routes) for x in tasks}
    return [{**by_id[x['id']], **{k: v for k, v in x.items() if k != 'sequence'}} for x in rows]


def page(ctx, data, plan=None):
    rows = [x for x in facts(ctx, data, plan) if matches(x, data)]
    metrics = {'total': len(rows), 'unscheduled': sum(x['scheduleState'] != 'full' for x in rows),
               'running': sum(x['executionState'] == 'running' for x in rows), 'risk': sum(bool(x['risks']) for x in rows)}
    rows = ordered([x for x in rows if metric_matches(x, data.get('metric'))], data)
    total, size = len(rows), data['pageSize']
    pages = max(1, (total+size-1)//size)
    number = min(data['page'], pages)
    counts = Counter(x['orderId'] for x in rows)
    window = rows[(number-1)*size:number*size]
    local = Counter(x['orderId'] for x in window)
    groups = [{'id': k, 'total': counts[k], 'pageCount': v} for k, v in local.items()]
    return {'items': hydrate(ctx, window), 'total': total, 'page': number, 'pageSize': size,
            'totalPages': pages, 'metrics': metrics, 'groupMeta': groups, 'planId': str(plan.pk) if plan else None}
