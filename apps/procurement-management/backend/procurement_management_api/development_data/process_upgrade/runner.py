"""Atomic repair of known seed data; never relax the live conversion guards."""
from copy import deepcopy
from types import SimpleNamespace

from django.core.management.base import CommandError
from django.db import transaction

from ...audit.services import log
from ...catalogs.models import Ledger
from ...shared.serializers import record, wire
from ...shared.services import signature, touch
from ...shared.snapshot_models import ImportedSnapshot
from ...tasks.models import ProcurementTask
from ...workshops.models import WorkshopTask
from ...workshops.planning import unit_hours
from ...workshops.process_routes import freeze_steps
from ..rebuild.common import require_development
from .inspection import DATASET, inspect


def facts(tasks):
    fields = ('id', 'ledger_id', 'procurement_task_id', 'production_line_id', 'assembly_line_id',
        'predecessor_id', 'quantity', 'operations', 'status', 'cycle', 'rework_start',
        'operation_totals', 'completed_quantity', 'handed_quantity', 'issued_at', 'required_date', 'sequence')
    return signature([{
        'task': {key: getattr(task, key) for key in fields},
        'reports': [record(x) for x in task.reports.all()],
        'handoffs': [record(x) for x in task.handoffs.all()],
        'allocations': [record(x) for x in task.allocations.all()],
    } for task in tasks])


def describe(plan):
    return {'dataset': DATASET, 'signature': plan['signature'], 'taskCount': len(plan['tasks']),
        'stepCount': sum(len(x) for x in plan['steps'].values()),
        'estimatedUnitHours': str(plan['estimate']),
        'preservedReports': sum(len(x['reports']) for x in plan['before']['tasks']),
        'preservedHandoffs': sum(len(x['handoffs']) for x in plan['before']['tasks']),
        'skippedNonDevelopmentTaskIds': plan['skipped'],
        'tasks': [{'id': str(x.pk), 'number': x.procurement_task.number, 'status': x.status,
            'workshop': x.workshop.code, 'operations': x.operations, 'cycle': x.cycle} for x in plan['tasks']],
        'boundaries': ['仅修复已明确标识的开发数据，保留身份、报工、交接、数量与原计划快照。',
            '缺失工时使用明确的开发估算，不写入公共标准工艺，不改产品档案或仓储。']}


def verify_tasks(ids):
    tasks = list(WorkshopTask.objects.filter(pk__in=ids).prefetch_related('execution_steps')
        .order_by('created_at', 'id'))
    if len(tasks) != len(ids):
        raise CommandError('修复后的任务缺失')
    step_count = estimated_count = 0
    for task in tasks:
        steps = list(task.execution_steps.all())
        if (task.scheduling_mode != 'operation' or len(steps) != len(task.operations)
            or [step.position for step in steps] != list(range(len(task.operations)))
            or [step.name for step in steps] != task.operations
            or any(step.ledger_id != task.ledger_id for step in steps)):
            raise CommandError(f'{task.pk} 未正确切换逐工序模式')
        hours, _ = unit_hours(task)
        if hours is None:
            raise CommandError(f'{task.pk} 缺少当前轮次的工序工时')
        step_count += len(steps)
        estimated_count += sum(step.unit_hours is None and step.position >= task.rework_start
            for step in steps)
    return {'verifiedTasks': len(tasks), 'verifiedSteps': step_count,
        'estimatedActiveSteps': estimated_count}


def verify():
    require_development()
    previous = ImportedSnapshot.objects.filter(kind='developmentDataset', source_key=DATASET)\
        .order_by('-source_revision').first()
    if not previous:
        raise CommandError('尚未修复开发数据的工艺排产')
    return {'dataset': DATASET, **verify_tasks(previous.payload['taskIds'])}


def run(*, estimated_unit_hours='0.2', apply=False, expected_signature=None):
    require_development()
    if not apply:
        return {**describe(inspect(estimated_unit_hours)), 'applied': False}
    if not expected_signature:
        raise CommandError('执行修复前须传入预检返回的 --expected-signature')
    with transaction.atomic():
        initial = inspect(estimated_unit_hours)
        ledger_ids = {row.ledger_id for row in initial['tasks']}
        list(Ledger.objects.select_for_update().filter(pk__in=ledger_ids).order_by('pk'))
        list(WorkshopTask.objects.select_for_update().filter(pk__in=[x.pk for x in initial['tasks']]).order_by('pk'))
        plan = inspect(estimated_unit_hours)
        if plan['signature'] != expected_signature:
            raise CommandError('开发数据或工艺来源已变化，请重新预检')
        result = describe(plan)
        if not plan['tasks']:
            return {**result, 'applied': True, 'replayed': True}
        ctx = SimpleNamespace(user_id=DATASET, actor_user_id=DATASET, is_proxy=False)
        before_facts = facts(plan['tasks'])
        for task in plan['tasks']:
            totals = deepcopy(task.operation_totals)
            task.route_segment = plan['segments'][task.pk][0]
            freeze_steps(ctx, task, plan['routes'][task.pk], plan['steps'][task.pk])
            task.operation_totals = totals
            for step in task.execution_steps.filter(unit_hours__isnull=True):
                step.estimate_hours, step.estimate_cycle = plan['estimate'], task.cycle
                step.source_snapshot['developmentRepair'] = plan['routes'][task.pk]['developmentRepair']
                touch(step, ctx)
            touch(task, ctx)
        for task in plan['tasks']:
            log(ctx, task, 'development_process_upgrade', {'dataset': DATASET,
                'estimatedUnitHours': str(plan['estimate']), 'retainedStatus': task.status})
        current = list(WorkshopTask.objects.filter(pk__in=[x.pk for x in plan['tasks']]).order_by('created_at', 'id'))
        original_order = {x.pk: index for index, x in enumerate(plan['tasks'])}
        current.sort(key=lambda x: original_order[x.pk])
        if before_facts != facts(current):
            raise CommandError('执行事实发生变化，修复已回滚')
        for parent in ProcurementTask.objects.filter(pk__in={x.procurement_task_id for x in current}):
            touch(parent, ctx)
        result.update(applied=True, replayed=False,
            **verify_tasks([x.pk for x in current]))
        revision = ImportedSnapshot.objects.filter(kind='developmentDataset', source_key=DATASET).count() + 1
        payload = wire({'taskIds': [x.pk for x in current], 'before': plan['before'], 'result': result})
        ImportedSnapshot.objects.create(kind='developmentDataset', source_key=DATASET, source_revision=revision,
            payload=payload, content_signature=signature(payload), created_by_user_id=ctx.user_id)
        return result
