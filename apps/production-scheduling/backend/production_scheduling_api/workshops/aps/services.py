"""Atomic APS commands; legacy commands never wait on the APS mutex."""
from datetime import timedelta, date
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from ...catalogs.models import Ledger
from ...tasks.models import ProductionSource
from ...shared.errors import require, DomainError
from ...shared.services import signature, check_version, touch
from ...shared.serializers import wire
from ...audit.services import log
from ..task_services import require_execution
from .. import planning
from .models import (APSResource, APSCalendarDay, APSTransfer, APSPlan, APSPlanItem,
                     APSTaskPolicy, APSDailyLoad, APSException, APSMutex, APSCommand)
from . import queries as q
from . import policy as scheduling_policy


def execute(ctx, action, data, callback):
    ctx.require_business()  # Always reauthorize, including durable replay.
    if action.startswith('auto:'):
        scheduling_policy.require_automatic()  # A historical command replay cannot bypass suspension.
    with transaction.atomic():
        APSMutex.objects.select_for_update().get(key='shared')
        digest = signature([ctx.user_id, action, data])
        previous = APSCommand.objects.filter(operation_id=data['operationId']).first()
        if previous:
            require(previous.signature == digest, '操作 ID 已用于其他内容', code='IDEMPOTENCY_CONFLICT', status=409)
            return previous.result
        result = wire(callback())
        APSCommand.objects.create(operation_id=data['operationId'], signature=digest, result=result, created_by_user_id=ctx.user_id)
        return result


def save_resource(ctx, pk, data):
    obj = APSResource.objects.get(pk=pk)
    check_version(obj, data['expectedVersion'])
    obj.staff, obj.daily_hours, obj.weekdays, obj.confirmed = data['staff'], data['dailyHours'], sorted(set(data['weekdays'])), data['confirmed']
    touch(obj, ctx)
    check_transfers()
    log(ctx, obj, 'aps.resource', q.resource_row(obj), object_type='aps_resource')
    return q.resource_row(obj)


def save_day(ctx, data):
    resource = APSResource.objects.get(pk=data['resourceId'])
    check_version(resource, data['expectedVersion'])
    if data['remove']:
        APSCalendarDay.objects.filter(resource=resource, date=data['date']).delete()
    else:
        APSCalendarDay.objects.update_or_create(resource=resource, date=data['date'], defaults={
            'staff': data['staff'], 'daily_hours': data['dailyHours'], 'reason': data['reason'], 'created_by_user_id': ctx.user_id})
    touch(resource, ctx)
    check_transfers()
    log(ctx, resource, 'aps.calendar', wire(data), object_type='aps_resource')
    return q.resource_row(resource)


def transfer_row(x):
    return {'id': str(x.pk), 'version': str(x.row_version), 'sourceId': str(x.source_id), 'targetId': str(x.target_id),
            'start': x.start.isoformat(), 'end': x.end.isoformat(), 'staff': x.staff,
            'dailyHours': str(x.daily_hours), 'reason': x.reason, 'cancelled': x.cancelled}


def check_transfers(transfers=None):
    transfers = list(APSTransfer.objects.filter(cancelled=False)) if transfers is None else transfers
    if not transfers:
        return
    facts = q.CapacityFacts(min(x.start for x in transfers), max(x.end for x in transfers))
    facts.transfers = transfers
    outgoing = {}
    for transfer in transfers:
        source, target = facts.ids[str(transfer.source_id)], facts.ids[str(transfer.target_id)]
        require(facts.resources[source].confirmed and facts.resources[target].confirmed, '借调双方须先确认工作日历')
        for day in q.dates(transfer.start, transfer.end):
            staff, source_hours = facts.day(source, day)
            _, target_hours = facts.day(target, day)
            require(source_hours >= transfer.daily_hours and target_hours >= transfer.daily_hours, '借调日期须为双方工作日，借调工时不得超过双方当日工时')
            key = (source, day)
            outgoing[key] = outgoing.get(key, 0) + transfer.staff
            require(outgoing[key] <= staff, '调出人数超出原车间可用人数，不允许转借借入人数')
            require(facts.available(source, day) >= 0, '借调后车间产能不得为负')


def save_transfer(ctx, pk, data):
    require(data['sourceId'] != data['targetId'], '调入和调出车间不能相同')
    require(data['start'] <= data['end'] and (data['end']-data['start']).days < 366, '借调日期范围应为 1 至 366 天')
    obj = APSTransfer.objects.get(pk=pk) if pk else APSTransfer(created_by_user_id=ctx.user_id)
    if pk:
        require(data.get('expectedVersion'), '缺少当前借调版本')
        check_version(obj, data['expectedVersion'])
    for field, key in [('source_id', 'sourceId'), ('target_id', 'targetId'), ('start', 'start'), ('end', 'end'), ('staff', 'staff'), ('daily_hours', 'dailyHours'), ('reason', 'reason'), ('cancelled', 'cancelled')]:
        setattr(obj, field, data[key])
    touch(obj, ctx)
    check_transfers()
    log(ctx, obj, 'aps.transfer', object_type='aps_transfer')
    return transfer_row(obj)


def preview_transfer(ctx, data):
    require(data['sourceId'] != data['targetId'], '调入和调出车间不能相同')
    q.window(data)
    transfers = list(APSTransfer.objects.filter(cancelled=False).exclude(pk=data.get('transferId')))
    if not data['cancelled']:
        transfers.append(APSTransfer(source_id=data['sourceId'], target_id=data['targetId'], start=data['start'],
                                    end=data['end'], staff=data['staff'], daily_hours=data['dailyHours']))
    before = q.CapacityFacts(data['start'], data['end'])
    after = q.CapacityFacts(data['start'], data['end'])
    after.transfers = transfers
    try:
        check_transfers(transfers)
        error = ''
    except DomainError as exc:
        error = str(exc)
    load, _ = q.loads(ctx, data['start'], data['end'])
    used = {(x['workshop'], x['date']): Decimal(x['used']) for x in load}
    codes = [after.ids[str(data[key])] for key in ('sourceId', 'targetId')]
    return {'valid': not error, 'error': error, 'items': [
        {'date': day, 'workshop': code, 'before': before.available(code, day), 'after': after.available(code, day),
         'used': used.get((code, day.isoformat()), q.ZERO),
         'overloaded': used.get((code, day.isoformat()), q.ZERO) > after.available(code, day)}
        for day in q.dates(data['start'], data['end']) for code in codes]}


def plan_row(obj, details=False):
    result = {'id': str(obj.pk), 'version': str(obj.row_version), 'name': obj.name, 'status': obj.status,
              'baseToken': obj.base_token, 'start': obj.start.isoformat(), 'end': obj.end.isoformat(),
              'ledgerIds': [], 'publishedAt': obj.published_at, 'overrideReason': obj.override_reason,
              'validation': obj.validation, 'history': obj.history, 'createdBy': obj.created_by_user_id}
    if details:
        result['items'] = [{'taskId': str(x.task_id), 'start': x.start.isoformat() if x.start else None,
                            'end': x.end.isoformat() if x.end else None, 'priority': x.priority, 'locked': x.locked,
                            'dailyLoad': x.daily_load, 'before': x.before} for x in obj.items.all()]
    return result


def plan_for(pk):
    from ...shared.services import find
    return find(APSPlan, pk)


def assert_fresh(ctx, plan):
    require(plan.base_token == q.baseline(ctx), '排程基线已变化，请比较并重新建立草案；当前草案已保留', code='APS_BASELINE_CONFLICT', status=409)


def save_plan(ctx, pk, data):
    q.window(data)
    plan = plan_for(pk) if pk else APSPlan(created_by_user_id=ctx.user_id, base_token=q.baseline(ctx))
    if pk:
        check_version(plan, data.get('expectedVersion'))
        require(plan.status == 'draft', '已发布方案不可修改', status=409)
        assert_fresh(ctx, plan)
    plan.name, plan.start, plan.end = data['name'], data['start'], data['end']
    plan.ledger_ids = []  # All tasks share the production workspace.
    ids = [x['taskId'] for x in data['items']]
    require(len(ids) == len(set(ids)), '任务重复')
    tasks = {x.pk: x for x in q.prepared(q.base(ctx).filter(pk__in=ids))}
    require(len(tasks) == len(ids), '任务不存在或无权访问', status=404)
    existing = {x.task_id: x for x in plan.items.all()} if pk else {}
    for item in data['items']:
        task = tasks[item['taskId']]
        require(not item['start'] or not item['end'] or item['start'] <= item['end'], '计划结束不得早于开始')
        require((not item['start'] or plan.start <= item['start'] <= plan.end) and (not item['end'] or plan.start <= item['end'] <= plan.end), '任务日期须在方案范围内')
        policy = getattr(task, 'aps_policy', None)
        current = {'start': task.plan_details.get('plannedStart'), 'end': task.plan_details.get('plannedEnd'),
                   'priority': policy.priority if policy else 0, 'locked': policy.locked if policy else False, 'version': str(task.row_version)}
        changing = current['start'] != (item['start'].isoformat() if item['start'] else None) or current['end'] != (item['end'].isoformat() if item['end'] else None)
        require(not changing or not (task.aps_started or task.status in ('running', 'done', 'handed_off') or (policy and policy.locked)), '已开工、已完成或已锁定任务不能改期')
    touch(plan, ctx)
    keep = []
    for item in data['items']:
        task = tasks[item['taskId']]
        policy = getattr(task, 'aps_policy', None)
        old = existing.get(task.pk)
        same = old and old.start == item['start'] and old.end == item['end']
        obj = old or APSPlanItem(plan=plan, task=task, before={
            'start': task.plan_details.get('plannedStart'), 'end': task.plan_details.get('plannedEnd'),
            'priority': policy.priority if policy else 0, 'locked': policy.locked if policy else False,
            'version': str(task.row_version), 'name': task.item_name}, created_by_user_id=ctx.user_id)
        obj.start, obj.end, obj.priority, obj.locked = item['start'], item['end'], item['priority'], item['locked']
        if not same:
            obj.daily_load = {}
        obj.save()
        keep.append(obj.pk)
    plan.items.exclude(pk__in=keep).delete()
    plan.validation = {}
    plan.save(update_fields=['validation'])
    log(ctx, plan, 'aps.draft', object_type='aps_plan')
    return plan_row(plan, True)


def confirmed_workshops():
    return set(APSResource.objects.filter(confirmed=True).values_list('code', flat=True))


BASE_WORKSHOPS = {'sheet', 'wood', 'assembly'}


def auto_schedule(ctx, plan, data):
    scheduling_policy.require_automatic()
    assert_fresh(ctx, plan)
    confirmed = confirmed_workshops()
    require(BASE_WORKSHOPS <= confirmed, '请先确认钣金、木工、装配车间的工作日历')
    ids = data['taskIds']
    require(not data['replace'] or ids, '重新排程须明确选择任务')
    query = q.base(ctx).exclude(status__in=['running', 'done', 'handed_off'])
    if ids:
        query = query.filter(pk__in=ids)
    tasks = list(q.prepared(query))
    if ids:
        require(len(set(ids)) == len(ids), '自动排程任务重复')
        require({x.pk for x in tasks} == set(ids), '选中任务不存在、已开工完成或不在方案范围内', code='APS_AUTO_INELIGIBLE', status=409)
    routes = q.legacy_routes(tasks)
    selected_items = {x.task_id: x for x in plan.items.all()}
    skipped, candidates = [], []
    for task in tasks:
        policy = getattr(task, 'aps_policy', None)
        item = selected_items.get(task.pk)
        a, b = (item.start, item.end) if item else (task.plan_details.get('plannedStart'), task.plan_details.get('plannedEnd'))
        reason = '任务已锁定或开工' if task.aps_started or (policy and policy.locked) or (item and item.locked) else '缺少工时' if q.remaining(task, routes) is None else '已有完整计划或部分人工日期' if (a or b) and not data['replace'] else None
        if task.workshop.code not in confirmed:
            reason = '车间产能尚未确认'
        if reason:
            skipped.append({'taskId': str(task.pk), 'name': task.item_name, 'workshopName': q.CODES[task.workshop.code], 'orderNumber': task.procurement_task.number, 'reason': reason})
        else:
            candidates.append(task)
    # Remove selected old allocations in the trial only, before calculating free capacity.
    for task in candidates:
        item = selected_items.get(task.pk) or APSPlanItem(plan=plan, task=task, before=q.row(task, routes), priority=getattr(getattr(task, 'aps_policy', None), 'priority', 0), created_by_user_id=ctx.user_id)
        item.start = item.end = None
        item.daily_load = {}
        item.save()
        selected_items[task.pk] = item
    rows, facts = q.loads(ctx, plan.start, plan.end, plan)
    used = {(x['workshop'], x['date']): Decimal(x['used']) for x in rows}
    all_tasks = {x.pk: x for x in q.base(ctx).select_related('workshop')}
    pending = sorted(candidates, key=lambda x: (-(selected_items[x.pk].priority if x.pk in selected_items else getattr(getattr(x, 'aps_policy', None), 'priority', 0)), x.required_date or date.max, x.sequence, str(x.pk)))
    while pending:
        progress = False
        for task in list(pending):
            if task.predecessor_id in {x.pk for x in pending}:
                continue
            progress = True
            pending.remove(task)
            earliest = max(plan.start, timezone.localdate(), date.fromisoformat(task.plan_details['materialReadyDate']) if task.plan_details.get('materialReadyDate') else date.min)
            predecessor = all_tasks.get(task.predecessor_id)
            previous = selected_items.get(task.predecessor_id)
            if predecessor and predecessor.status not in ('done', 'handed_off'):
                value = previous.end if previous else predecessor.plan_details.get('plannedEnd')
                if not value:
                    skipped.append({'taskId': str(task.pk), 'name': task.item_name, 'reason': '前道尚未排程'})
                    continue
                earliest = max(earliest, (date.fromisoformat(value) if isinstance(value, str) else value) + timedelta(days=1))
            demand = q.remaining(task, routes)
            remaining = demand
            allocation = {}
            for day in q.dates(earliest, plan.end):
                key = (task.workshop.code, day.isoformat())
                free = max(q.ZERO, facts.available(task.workshop.code, day)-used.get(key, q.ZERO))
                amount = min(remaining, free)
                if amount > 0:
                    allocation[day.isoformat()] = q.text_number(amount)
                    remaining -= amount
                if remaining <= 0:
                    break
            if remaining > 0 or not allocation:
                skipped.append({'taskId': str(task.pk), 'name': task.item_name, 'reason': '方案区间内产能不足'})
                continue
            item = selected_items[task.pk]
            item.start, item.end, item.daily_load = date.fromisoformat(min(allocation)), date.fromisoformat(max(allocation)), allocation
            item.save()
            for day, amount in allocation.items():
                key = (task.workshop.code, day)
                used[key] = used.get(key, q.ZERO) + Decimal(amount)
        if not progress:
            skipped += [{'taskId': str(x.pk), 'name': x.item_name, 'reason': '前后道关系循环'} for x in pending]
            break
    if data['replace'] and any(x['taskId'] in {str(t.pk) for t in candidates} for x in skipped):
        raise DomainError('选中任务未能全部重排，已保留原草案；请调整区间或产能', code='APS_AUTO_UNPLACED', detail={'skipped': skipped})
    # Failed candidates stay in the pool, never leave incomplete draft entries.
    plan.items.filter(start__isnull=True, end__isnull=True).delete()
    plan.validation = {}
    touch(plan, ctx)
    return {**plan_row(plan, True), 'skipped': skipped}


def publish(ctx, plan, data):
    # Global mutex -> ledgers -> procurement tasks. Legacy commands use ledger -> task
    # and never take the APS mutex, so the lock ordering has no reverse edge.
    list(Ledger.objects.select_for_update().order_by('id'))
    task_ids = q.base(ctx).values_list('procurement_task_id', flat=True)
    list(ProductionSource.objects.select_for_update().filter(pk__in=task_ids).order_by('id'))
    assert_fresh(ctx, plan)
    require(plan.status == 'draft', '已发布方案不可修改', status=409)
    q.window({'start': plan.start, 'end': plan.end})
    items = list(plan.items.order_by('task_id'))
    require(items, '空方案不能发布')
    tasks = {task.pk: task for task in q.prepared(q.base(ctx).filter(pk__in=[item.task_id for item in items]))}
    require(len(tasks) == len(items), '方案任务已取消或无权访问', status=404)
    # Only write constraints remain here. Scheduling decisions are made manually;
    # capacity, working days, hours and dependencies never gate publication.
    for item in items:
        task = tasks[item.task_id]
        require(item.start and item.end, '计划起止日期不完整')
        require(item.start <= item.end, '计划结束不得早于开始')
        require(plan.start <= item.start <= item.end <= plan.end, '任务日期须在方案范围内')
        require_execution(ctx, task)
        current_policy = getattr(task, 'aps_policy', None)
        require(not task.aps_started and task.status not in ('running', 'done', 'handed_off'), '任务已开工或完成，请重新建立草案', status=409)
        changing = task.plan_details.get('plannedStart') != item.start.isoformat() or task.plan_details.get('plannedEnd') != item.end.isoformat()
        require(not changing or not (current_policy and current_policy.locked), '已锁定任务不能改期', status=409)
    history = []
    for item in items:
        task = tasks[item.task_id]
        history.append({'taskId': str(task.pk), 'before': item.before, 'start': item.start, 'end': item.end,
                        'priority': item.priority, 'locked': item.locked})
        planning.save_plan(ctx, task, {'expectedVersion': str(task.row_version), 'plannedStart': item.start, 'plannedEnd': item.end})
        APSTaskPolicy.objects.update_or_create(task=task, defaults={'priority': item.priority, 'locked': item.locked, 'created_by_user_id': ctx.user_id})
        APSDailyLoad.objects.filter(task=task).delete()
        if item.daily_load:
            APSDailyLoad.objects.bulk_create([APSDailyLoad(task=task, date=day, hours=hours, source_signature=q.task_signature(task), created_by_user_id=ctx.user_id) for day, hours in item.daily_load.items()])
    plan.status, plan.published_at, plan.override_reason = 'published', timezone.now(), data['reason']
    plan.validation, plan.history = {}, wire(history)
    touch(plan, ctx)
    log(ctx, plan, 'aps.publish', {'reason': data['reason']}, object_type='aps_plan')
    return {**plan_row(plan, True), 'requiresOverride': False}


def exception_row(obj):
    return {'id': str(obj.pk), 'version': str(obj.row_version), 'title': obj.title, 'kind': obj.kind,
            'ownerUserId': obj.owner_user_id, 'ownerName': obj.owner_name, 'status': obj.status,
            'taskId': str(obj.task_id) if obj.task_id else None, 'resourceId': str(obj.resource_id) if obj.resource_id else None,
            'notes': obj.notes}


def save_exception(ctx, pk, data):
    owner = ctx.employee(data['ownerUserId'], business=True)
    if data['taskId']:
        require(q.base(ctx).filter(pk=data['taskId']).exists(), '任务不存在或无权访问', status=404)
    obj = APSException.objects.get(pk=pk) if pk else APSException(created_by_user_id=ctx.user_id)
    if pk:
        check_version(obj, data.get('expectedVersion'))
    for field, key in [('title', 'title'), ('kind', 'kind'), ('task_id', 'taskId'), ('resource_id', 'resourceId'), ('status', 'status'), ('owner_user_id', 'ownerUserId')]:
        setattr(obj, field, data[key])
    obj.owner_name = owner.get('name') or data['ownerUserId']
    obj.notes = [*obj.notes, {'userId': ctx.user_id, 'at': timezone.now().isoformat(), 'note': data['note'], 'status': data['status']}]
    touch(obj, ctx)
    log(ctx, obj, 'aps.exception', object_type='aps_exception')
    return exception_row(obj)
