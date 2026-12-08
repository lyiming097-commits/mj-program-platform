"""Frozen material requirements and independently loaded warehouse inspection."""
from decimal import Decimal
from uuid import UUID, uuid4
from django.apps import apps
from rest_framework.views import APIView

from .access.queries import context
from .shared.errors import DomainError, require
from .shared.views import item_response
from .production_bridge.models import ProductionIntegratedExecution, ProductionIncomingBatch
from .production_bridge.transport import call
from .workshops.task_services import task_for, readable_tasks

# Material inspection is also deployable before the independent sheet-receiving
# migration. Never import or activate that workflow just to read existing tasks.
try:
    ReceivedProductionLine = apps.get_model('production_scheduling_api', 'ReceivedProductionLine')
except LookupError:
    ReceivedProductionLine = None


def requirement(material, task=None):
    item = material['item']
    return {'key': material.get('feedingLineId') or material['runLineId'],
        'code': item['code'], 'name': item['name'], 'unit': item['unit'],
        'requiredQuantity': format(Decimal(material['quantity']), '.6f'),
        'taskId': material.get('taskId'), 'feedingLineId': material.get('feedingLineId'),
        'routePosition': material.get('routePosition'),
        'workshopName': task.workshop.name if task else ''}


def requirements_for_tasks(tasks):
    """Only frozen execution payloads/plans; never the current BOM or live stock."""
    tasks = {str(task.pk): task for task in tasks}
    result = {pk: [] for pk in tasks}
    integrated = set()
    for relation in ProductionIntegratedExecution.objects.filter(task_id__in=tasks).select_related('batch'):
        pk = str(relation.task_id)
        integrated.add(pk)
        seen = set()
        for line in relation.batch.payload['lines']:
            for material in line.get('materials', []):
                if relation.batch.payload.get('planningOnly'):
                    if material['runLineId'] not in seen:
                        result[pk].append(requirement(material))
                        seen.add(material['runLineId'])
                    continue
                if material.get('taskId') != pk or material['feedingLineId'] in seen:
                    continue
                seen.add(material['feedingLineId'])
                result[pk].append(requirement(material, tasks[pk]))
    from .workshops.feeding_models import ProductionFeedingTaskLine
    for line in ProductionFeedingTaskLine.objects.filter(task_id__in=set(tasks)-integrated).select_related('plan'):
        snapshot = line.plan.source_snapshot
        result[str(line.task_id)].append({'key': str(line.pk), 'code': snapshot.get('code', ''),
            'name': snapshot.get('name', '未注明材料'), 'unit': snapshot.get('unit', ''),
            'requiredQuantity': format(line.quantity, '.6f'), 'taskId': str(line.task_id),
            'feedingLineId': str(line.pk), 'workshopName': tasks[str(line.task_id)].workshop.name})
    return result


def received_requirements(row, tasks=None):
    if row.batch_id:
        if tasks is None:
            tasks = {str(r.task_id): r.task for r in row.batch.executions.select_related('task__workshop')}
        materials = [m for line in row.batch.payload['lines'] for m in line.get('materials', [])]
        return list({m['runLineId']: {**requirement(m, tasks.get(m.get('taskId'))), 'key': m['runLineId']}
                     for m in materials}.values())
    return [requirement(m) for m in row.payload['materials']]


def unlinked(requirements):
    return {'state': 'unlinked', 'asOf': None, 'items': [{**row, 'companies': [],
        'state': 'unassigned', 'reason': '未关联仓储／用料映射待确认',
        'reservedQuantity': None, 'consumedQuantity': None, 'shortageQuantity': None} for row in requirements]}


def remote(payload, requirements):
    if not requirements:
        return {'state': 'not_required', 'asOf': None, 'items': []}
    try:
        value = call('materials/availability', {'operationId': str(uuid4()), **payload})
    except DomainError as exc:
        if exc.status in (404, 405) and exc.code in ('HTTP_404', 'HTTP_405', 'BRIDGE_REJECTED', 'WAREHOUSE_REJECTED'):
            raise DomainError('材料库存查询接口尚未就绪，请在配套后端更新后重试', code='MATERIAL_API_NOT_READY', status=503) from exc
        raise
    require(isinstance(value, dict) and isinstance(value.get('items'), list),
        '材料库存查询响应无效', code='BRIDGE_INVALID_RESPONSE', status=502)
    expected = {r['key']: r for r in requirements}
    rows = value['items']
    require(all(isinstance(r, dict) and isinstance(r.get('key'), str) for r in rows),
        '材料库存查询响应无效', code='BRIDGE_INVALID_RESPONSE', status=502)
    require(len(rows) == len(expected) and {r.get('key') for r in rows} == set(expected),
        '材料库存查询与冻结需求不一致', code='MATERIAL_SOURCE_CHANGED', status=409)
    for row in rows:
        frozen = expected[row['key']]
        require(all(row.get(k) == frozen[k] for k in ('code', 'unit', 'requiredQuantity')),
            '材料库存查询与冻结需求不一致', code='MATERIAL_SOURCE_CHANGED', status=409)
        row['workshopName'] = frozen.get('workshopName', '')
    return value


def for_tasks(ctx, tasks):
    """Batch local facts and send one request per independent source batch."""
    tasks = list(tasks)
    versions = {task.pk: task.row_version for task in tasks}
    requirements = requirements_for_tasks(tasks)
    relations = list(ProductionIntegratedExecution.objects.filter(task_id__in=versions).select_related('batch'))
    incoming = {row.batch_id: row for row in ReceivedProductionLine.objects.filter(
        batch_id__in={r.batch_id for r in relations}).select_related('dispatch', 'registration')} if ReceivedProductionLine else {}
    groups, rows, observations = {}, [], []
    integrated = {r.task_id for r in relations}
    unverified = len(integrated) != len(tasks) or not tasks
    for task in tasks:
        if task.pk not in integrated:
            rows.extend(unlinked(requirements[str(task.pk)])['items'])
    for relation in relations:
        require(relation.batch.status == 'active', '执行来源已撤回或正在撤回', code='MATERIAL_SOURCE_INACTIVE', status=409)
        row = incoming.get(relation.batch_id)
        if row:
            require(row.active and row.dispatch.status == 'received', '来单已撤回或正在撤回', status=409)
            if not row.registration_id or row.registration.status != 'sent':
                unverified = True
                rows.extend(unlinked(requirements[str(relation.task_id)])['items'])
                continue
        groups.setdefault(relation.batch_id, []).append(str(relation.task_id))
    for batch_id, task_ids in groups.items():
        # Preserve the warehouse's 200-target limit through procurement chunking.
        result = remote({'batchId': str(batch_id), 'taskIds': task_ids},
            [r for pk in task_ids for r in requirements[pk]])
        rows.extend(result['items'])
        if result.get('asOf'): observations.append(result['asOf'])
    latest = dict(readable_tasks(ctx).filter(pk__in=versions).values_list('pk', 'row_version'))
    require(latest == versions and ProductionIncomingBatch.objects.filter(
        pk__in={r.batch_id for r in relations}, status='active').count() == len({r.batch_id for r in relations}),
        '任务在查询期间变化，请重新读取', code='MATERIAL_SOURCE_CHANGED', status=409)
    require(not incoming or ReceivedProductionLine.objects.filter(pk__in=[r.pk for r in incoming.values()], active=True,
        dispatch__status='received').count() == len(incoming),
        '来单在查询期间变化，请重新读取', code='MATERIAL_SOURCE_CHANGED', status=409)
    return {'items': rows, 'asOf': min(observations) if observations else None,
            'state': 'ready' if observations else 'unlinked' if unverified else 'not_required'}


def for_task(ctx, task):
    return for_tasks(ctx, [task])


class TaskMaterialAvailability(APIView):
    def get(self, request, pk):
        ctx = context(request)
        ctx.require_business()
        require(not request.query_params, '材料库存查询不接受额外筛选参数')
        return item_response(for_task(ctx, task_for(ctx, pk)))


class SheetMaterialAvailability(APIView):
    def get(self, request, kind, pk):
        ctx = context(request)
        ctx.require_business()
        require(set(request.query_params) == {'lineId'}, '请选择任务单中的生产明细')
        try:
            line_id = UUID(request.query_params['lineId'])
        except (ValueError, TypeError):
            require(False, '任务单明细身份无效')
        sheet = None
        if ReceivedProductionLine:
            from .task_handoff import queries as received
            sheet = received.sheets(ctx, kind, {}).filter(pk=pk).first()
        if sheet:
            row = sheet.lines.select_related('dispatch', 'batch', 'registration').filter(pk=line_id, active=True).first()
            require(row, '明细不属于此任务单', status=404)
            require(row.dispatch.status == 'received', '来单已撤回或正在撤回', status=409)
            version = row.row_version
            result = remote({'dispatchId': str(row.dispatch_id), 'sheetLineId': str(row.source_line_id),
                             'sourceSignature': sheet.source_signature}, received_requirements(row))
            require(ReceivedProductionLine.objects.filter(pk=row.pk, row_version=version, active=True,
                dispatch__status='received').exists(), '来单在查询期间变化，请重新读取', code='MATERIAL_SOURCE_CHANGED', status=409)
            return item_response(result)
        from .workshops.aps import sheet_list
        sheet = sheet_list.sheets(ctx, kind, {}).filter(pk=pk).first()
        require(sheet, '任务单不存在或无权访问', status=404)
        line = sheet.lines.filter(pk=line_id).first()
        require(line, '明细不属于此任务单', status=404)
        from .workshops.production_sheets.models import ProductionSheetExecution
        tasks = list(readable_tasks(ctx).filter(pk__in=ProductionSheetExecution.objects.filter(line=line).values('task_id'))
            .select_related('workshop')) if kind == 'production' else list(line.workshop_tasks.select_related('workshop'))
        if kind != 'production':
            ids = [task.pk for task in tasks]
            tasks = list(readable_tasks(ctx).filter(pk__in=ids).select_related('workshop'))
        return item_response(for_tasks(ctx, tasks))
