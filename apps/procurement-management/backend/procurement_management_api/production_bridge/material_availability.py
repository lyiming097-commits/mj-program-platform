"""Read-only material inspection; never synchronizes facts or reserves stock."""
from decimal import Decimal, InvalidOperation, localcontext
from contextlib import contextmanager
from uuid import UUID
from django.apps import apps

from django.db import connection, transaction
from django.utils.dateparse import parse_datetime
from ..shared.errors import require
from ..shared.services import signature
from ..warehouse_sync.reservations.client import ReservationClient
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..workshops.feeding_models import ProductionFeedingTaskLine
from .models import ProductionReleaseBatch

# Keep this read API independent of the separately deployed task-sheet workflow.
try:
    ProductionSheetClaim = apps.get_model('procurement_management_api', 'ProductionSheetClaim')
except LookupError:
    ProductionSheetClaim = None

REASONS = {'unassigned': '用料映射待确认', 'unmatched': '仓储未匹配此物料',
    'unit_mismatch': '仓储物料单位不一致', 'version_mismatch': '预留来源或版本待核对',
    'inconsistent': '仓储预留关联数量待核对'}


def source(data):
    """Only persisted, effective procurement sources may select material identities."""
    require(isinstance(data, dict) and not set(data) - {
        'operationId', 'batchId', 'dispatchId', 'sheetLineId', 'sourceSignature', 'taskId', 'taskIds'}, '材料来源参数无效')
    try:
        for key in ('operationId', 'batchId', 'dispatchId', 'sheetLineId', 'taskId'):
            if data.get(key): UUID(str(data[key]))
    except (ValueError, TypeError): require(False, '材料来源身份无效')
    require(bool(data.get('batchId')) != bool(data.get('dispatchId')), '须指定执行批次或来单明细')
    task_ids = data.get('taskIds')
    require(task_ids is None or isinstance(task_ids, list) and bool(task_ids) and len(task_ids) <= 200
        and all(isinstance(pk, str) for pk in task_ids) and len(set(task_ids)) == len(task_ids), '执行任务范围无效')
    require(not task_ids or data.get('batchId') and not data.get('taskId'), '执行任务范围无效')
    if task_ids:
        try:
            for pk in task_ids: UUID(pk)
        except (ValueError, TypeError): require(False, '执行任务身份无效')
    batch, claim = None, None
    if data.get('batchId'):
        batch = ProductionReleaseBatch.objects.select_related('intent__product__task__ledger', 'intent__run').filter(pk=data['batchId']).first()
        require(batch and batch.status == 'accepted', '任务批次未确认或已经撤回', code='MATERIAL_SOURCE_INACTIVE', status=409)
        task, product, split_key, ledger_id = batch.intent.product.task, batch.intent.product_id, batch.intent.split_key, batch.ledger_id
        materials = [m for line in batch.payload['lines'] for m in line.get('materials', [])]
        selected = task_ids or ([data['taskId']] if data.get('taskId') else None)
        if selected:
            require(batch.executions.filter(task_id__in=selected).count() == len(selected), '执行任务不属于此批次', status=404)
            materials = [m for m in materials if m.get('taskId') in selected]
        claim = ProductionSheetClaim.objects.select_related('dispatch__freeze').filter(batch=batch).first() if ProductionSheetClaim else None
    else:
        require(ProductionSheetClaim is not None, '任务单来单接口尚未就绪，请先完成配套更新', code='MATERIAL_API_NOT_READY', status=503)
        require(data.get('sheetLineId') and data.get('sourceSignature'), '来单明细身份不完整')
        claim = ProductionSheetClaim.objects.select_related('dispatch__freeze', 'batch__intent__product__task').filter(
            dispatch_id=data['dispatchId'], sheet_line_id=data['sheetLineId']).first()
        require(claim and claim.dispatch.freeze.signature == data['sourceSignature'], '来单来源不存在或已变化', status=409)
        raw = next((r for r in claim.dispatch.freeze.snapshot['lines'] if r['sheetLineId'] == data['sheetLineId']), None)
        require(raw, '来单明细不存在', status=404)
        from ..tasks.models import TaskProduct
        obj = TaskProduct.objects.select_related('task__ledger').filter(pk=raw['productId'], ledger_id=claim.ledger_id).first()
        require(obj, '产品来源不存在', status=404)
        task, product, split_key, ledger_id = obj.task, obj.pk, raw['splitKey'], claim.ledger_id
        # A pending execution registration must not make a read create that registration.
        batch = claim.batch
        materials = [m for line in batch.payload['lines'] for m in line.get('materials', [])] if batch else raw['materials']
    require(task.status not in ('cancelled', 'closed', 'archived') and task.ledger.enabled,
            '采购来源已停用或关闭', code='MATERIAL_SOURCE_INACTIVE', status=409)
    if claim:
        require(claim.active and claim.dispatch.status in ('pending', 'received'), '来单已撤回或正在撤回', code='MATERIAL_SOURCE_INACTIVE', status=409)
    if batch:
        require(batch.status == 'accepted', '执行批次已失效', code='MATERIAL_SOURCE_INACTIVE', status=409)
    rows = list(ProductionFeedingTaskLine.objects.filter(pk__in=[m.get('feedingLineId') for m in materials if m.get('feedingLineId')])
                .select_related('plan__owner', 'plan__bom_line__run', 'task__workshop').order_by('pk'))
    feeding = {str(row.pk): row for row in rows}
    owners = {r.owner_key: r for r in WarehouseReservationOwner.objects.filter(product_id=product, split_key=split_key, ledger_id=ledger_id)}
    targets, items, seen = [], [], set()
    for material in materials:
        key = material['runLineId'] if data.get('dispatchId') else material.get('feedingLineId') or material['runLineId']
        if key in seen: continue
        seen.add(key)
        line = feeding.get(material.get('feedingLineId'))
        owner_key = 'bom:' + material['sourceKey'] if material.get('sourceKey') else ''
        owner = line.plan.owner if line else owners.get(owner_key)
        item = material['item']
        target = {'key': key, 'code': item['code'], 'unit': item['unit'],
            'taskId': material.get('taskId'), 'feedingLineId': material.get('feedingLineId')}
        if owner and owner.remote_id:
            target.update(ownerKey=owner.owner_key, ownerId=owner.remote_id, ownerVersion=owner.remote_version,
                          sourceSignature=line.plan.source_signature if line else owner.source_signature)
        targets.append(target)
        items.append({'key': key, 'code': item['code'], 'name': item['name'], 'unit': item['unit'],
            'requiredQuantity': format(Decimal(material['quantity']), '.6f'), 'taskId': material.get('taskId'),
            'feedingLineId': material.get('feedingLineId'), 'routePosition': material.get('routePosition'),
            'workshopName': line.task.workshop.name if line else '',
            'reservedQuantity': None, 'consumedQuantity': None, 'shortageQuantity': None})
    stamp = [str(task.pk), task.row_version, task.status,
        [str(batch.pk), batch.row_version, batch.status] if batch else None,
        [str(claim.pk), claim.row_version, claim.active, claim.dispatch.row_version, claim.dispatch.status] if claim else None,
        [(str(r.pk), r.row_version, r.remote_id, r.remote_version, r.source_signature) for r in sorted(owners.values(), key=lambda o:str(o.pk))],
        [(str(r.pk), r.row_version, r.plan.row_version, r.plan.source_signature) for r in rows]]
    return {'scope': {'ledgerId': str(ledger_id), 'taskId': str(task.pk)}, 'targets': targets,
            'items': items, 'sourceVersion': signature(stamp)}


def decimal(value):
    try:
        require(isinstance(value, str) and len(value) <= 80, '仓储数量必须为十进制字符串', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        number = Decimal(value)
        require(number.is_finite() and 0 <= number < Decimal('1e50') and number.as_tuple().exponent >= -6,
                '仓储数量格式无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        return number
    except (InvalidOperation, TypeError, ValueError):
        require(False, '仓储数量格式无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)


@contextmanager
def snapshot():
    nested = connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor == 'postgresql' and not nested:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield


def response_rows(response, targets):
    valid = lambda condition: require(condition, '仓储材料响应缺失或格式无效', code='WAREHOUSE_INVALID_RESPONSE', status=502)
    valid(isinstance(response, dict) and isinstance(response.get('item'), dict))
    value = response['item']
    valid(all(isinstance(value.get(k), str) and value[k] for k in ('asOf', 'factVersion', 'scopeSignature')))
    try:
        observed = parse_datetime(value['asOf'])
    except ValueError:
        observed = None
    valid(observed is not None and observed.tzinfo is not None)
    materials, facts = value.get('materials'), value.get('facts')
    valid(isinstance(materials, list) and isinstance(facts, list))
    valid(all(isinstance(r, dict) and isinstance(r.get('code'), str) for r in materials)
          and all(isinstance(r, dict) and isinstance(r.get('key'), str) for r in facts))
    material_map, fact_map = {r['code']: r for r in materials}, {r['key']: r for r in facts}
    valid(len(material_map) == len(materials) == len({t['code'] for t in targets})
          and set(material_map) == {t['code'] for t in targets}
          and len(fact_map) == len(facts) == len(targets) and set(fact_map) == {t['key'] for t in targets})
    for material in materials:
        valid(type(material.get('matched')) is bool and isinstance(material.get('companies'), list))
        if material['matched']: valid(isinstance(material.get('unit'), str))
        companies = material['companies']
        valid(all(isinstance(c, dict) and all(isinstance(c.get(k), str) for k in
            ('companyId', 'companyName', 'companyStatus')) and type(c.get('allocatable')) is bool for c in companies))
        valid(len({c['companyId'] for c in companies}) == len(companies))
        for company in companies: decimal(company.get('availableQuantity'))
    valid(all(r.get('state') in {'verified', *REASONS} for r in facts))
    return value, material_map, fact_map


def read(data):
    # Capture local source state, then perform network IO outside all DB transactions.
    # The comparison after IO also detects withdrawal/registration while reading.
    with snapshot():
        prepared = source(data)
    if not prepared['items']:
        return {**prepared, 'items': [], 'asOf': None, 'state': 'not_required'}
    items, observations = [], []
    client = ReservationClient()
    with localcontext() as decimals:
        decimals.prec = 64
        for offset in range(0, len(prepared['targets']), 200):
            targets = prepared['targets'][offset:offset+200]
            response = client.request('production-materials/query', data={
                'materialCodes': sorted({t['code'] for t in targets}), 'scope': prepared['scope'], 'targets': targets})
            value, material_map, facts = response_rows(response, targets)
            observations.append({k: value[k] for k in ('asOf', 'factVersion', 'scopeSignature')})
            for row in prepared['items'][offset:offset+200]:
                material, fact = material_map.get(row['code']), facts[row['key']]
                require(material is not None, '仓储物料响应缺失', code='WAREHOUSE_INVALID_RESPONSE', status=502)
                state = fact.get('state', 'unassigned')
                if not material.get('matched'): state = 'unmatched'
                elif material.get('unit') != row['unit']: state = 'unit_mismatch'
                companies = material.get('companies', []) if material.get('matched') and material.get('unit') == row['unit'] else []
                for company in companies: decimal(company['availableQuantity'])
                output = {**row, 'state': state, 'reason': REASONS.get(state, ''),
                    'companies': companies, 'sourceCompanyId': value.get('sourceCompanyId'),
                    'sharedReservedQuantity': fact.get('sharedReservedQuantity'), 'asOf': value['asOf']}
                if output['sharedReservedQuantity'] is not None: decimal(output['sharedReservedQuantity'])
                if state == 'verified':
                    actual, held = decimal(fact.get('consumedQuantity')), decimal(fact.get('reservedQuantity'))
                    output.update(consumedQuantity=format(actual, '.6f'), reservedQuantity=format(held, '.6f'),
                        shortageQuantity=format(max(Decimal(0), decimal(row['requiredQuantity'])-actual-held), '.6f'))
                items.append(output)
    with snapshot():
        latest = source(data)
    require(prepared['sourceVersion'] == latest['sourceVersion'], '用料来源在查询期间变化，请重新读取', code='MATERIAL_SOURCE_CHANGED', status=409)
    return {'items': items, 'state': 'ready', 'sourceVersion': prepared['sourceVersion'],
            'asOf': min(o['asOf'] for o in observations), 'observations': observations}
