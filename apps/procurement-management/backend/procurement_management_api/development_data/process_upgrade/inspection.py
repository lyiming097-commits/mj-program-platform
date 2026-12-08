"""Read-only ownership checks, frozen route selection and preflight fingerprint."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.core.management.base import CommandError

from ...shared.serializers import record
from ...shared.services import signature
from ...tasks.models import TaskSource
from ...workshops.models import WorkshopTask
from ...workshops.process_catalog import PROCESSES, code_for
from ...workshops.process_routes import resolve_route, source_for_line
from ..rebuild.common import DATASET as REBUILD_DATASET
from ..scenarios.common import DATASET as SCENARIO_DATASET

DATASET = 'procurement-process-upgrade-v1'
ALLOWED_DATASETS = {REBUILD_DATASET, SCENARIO_DATASET}


def estimate_value(value):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0 or result.as_tuple().exponent < -6:
            raise ValueError()
    except (InvalidOperation, ValueError, TypeError):
        raise CommandError('开发估算须为正数，最多六位小数') from None
    return result


def ordered(tasks):
    """A stable topological order; never infer a different historical route."""
    pending, result = {row.pk: row for row in tasks}, []
    while pending:
        ready = [row for row in pending.values() if row.predecessor_id not in pending]
        if not ready:
            raise CommandError('车间前后道存在循环，停止修复')
        for row in sorted(ready, key=lambda x: (x.created_at, str(x.pk))):
            result.append(row)
            del pending[row.pk]
    return result


def inspect(estimated_unit_hours):
    estimate = estimate_value(estimated_unit_hours)
    candidates = list(WorkshopTask.objects.filter(scheduling_mode='legacy').exclude(status='cancelled')
        .select_related('workshop', 'production_line__item', 'production_line__order', 'assembly_line__target')
        .order_by('created_at', 'id'))
    ownership = defaultdict(set)
    for task_id, source in TaskSource.objects.filter(task_id__in=[x.procurement_task_id for x in candidates])\
            .values_list('task_id', 'document__source_app'):
        ownership[task_id].add(source)
    tasks = [x for x in candidates if ownership[x.procurement_task_id]
        and ownership[x.procurement_task_id] <= ALLOWED_DATASETS]
    tasks = ordered(tasks)
    groups = defaultdict(list)
    for task in tasks:
        groups[('production', task.production_line_id) if task.production_line_id
            else ('assembly', task.assembly_line_id)].append(task)
    routes, step_sets, segments = {}, {}, {}
    for group in groups.values():
        codes, names = [], []
        for segment, task in enumerate(group):
            selected = [code_for(name) for name in task.operations]
            if not selected or any(code not in PROCESSES for code in selected):
                raise CommandError(f'{task.pk} 的历史工艺为空或无法识别')
            if any(PROCESSES[code][1] != task.workshop.code for code in selected):
                raise CommandError(f'{task.pk} 的工序与车间不一致')
            if task.predecessor_id and task.predecessor_id not in {x.pk for x in group}:
                raise CommandError(f'{task.pk} 的前道不属于本次开发数据，停止修复')
            for report in task.reports.all():
                if report.operation_index >= len(selected) or report.cycle > task.cycle:
                    raise CommandError(f'{task.pk} 的报工工序或轮次异常')
            segments[task.pk] = (segment, len(codes), len(selected))
            codes.extend(selected)
            names.extend(task.operations)
        first = group[0]
        line = first.production_line
        if line:
            item, source = line.item, source_for_line(line)
        else:
            from ...catalogs.models import Item
            item = Item.objects.filter(code=first.item_code, unit=first.unit, enabled=True).first()
            source = first.assembly_line.target.source_snapshot
        route = resolve_route(item, first.unit, source,
            [{'processCode': code} for code in codes], assembly_only=not bool(line))
        if not route['canIssue'] or len(route['steps']) != len(names):
            raise CommandError(f'{first.pk} 的单位或工艺来源冲突，请先核对')
        route['developmentRepair'] = {'dataset': DATASET, 'routeBasis': 'preserved_seed_operations',
            'estimatedUnitHours': str(estimate), 'note': '开发估算，未经生产现场测时确认'}
        for step, name in zip(route['steps'], names):
            step['name'] = name
        for task in group:
            _, start, count = segments[task.pk]
            routes[task.pk], step_sets[task.pk] = route, route['steps'][start:start + count]
    snapshots = []
    for task in tasks:
        if task.execution_steps.exists():
            raise CommandError(f'{task.pk} 旧任务已有执行工序，停止修复')
        if task.warehouse_requests.exists() or task.feeding_lines.exists():
            raise CommandError(f'{task.pk} 已有正式仓储任务或领料关联，不能执行开发修复')
        snapshots.append({'task': record(task), 'reports': [record(x) for x in task.reports.all()],
            'handoffs': [record(x) for x in task.handoffs.all()]})
    before = {'tasks': snapshots}
    fingerprint = signature({'before': before, 'routes': {str(k): v for k, v in routes.items()}, 'estimate': estimate})
    return {'tasks': tasks, 'routes': routes, 'steps': step_sets, 'segments': segments,
        'estimate': estimate, 'before': before, 'signature': fingerprint,
        'skipped': [str(x.pk) for x in candidates if x not in tasks]}
