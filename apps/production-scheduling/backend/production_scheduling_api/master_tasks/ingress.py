"""Authenticated, versioned demand import. Never creates production or stock facts."""
from datetime import date
from uuid import UUID
from django.db import transaction
from django.utils.dateparse import parse_datetime
from ..shared.errors import require
from ..shared.services import signature
from ..production_bridge.ingress import quantity
from ..production_bridge.delivery import receive
from ..workshops.aps.models import APSMutex
from .models import ProductionMasterTask, ProductionMasterDemand, ProductionMasterSheetLine, ProductionMasterExecution, ProductionMasterRevision


def identity(data):
    require(data.get('sourceApp') == 'procurement-management', '总任务来源应用无效')
    try:
        return dict(source_app=data['sourceApp'], source_ledger_id=UUID(str(data['sourceLedgerId'])),
                    source_order_id=UUID(str(data['sourceOrderId'])), source_product_id=UUID(str(data['sourceProductId'])))
    except (KeyError, TypeError, ValueError):
        require(False, '总任务来源身份无效')


def apply(data):
    source_identity = identity(data)
    payload = data.get('payload')
    require(isinstance(payload, dict) and signature(payload) == data.get('sourceSignature'), '总任务内容签名不一致', status=409)
    require(type(data.get('sourceRevision')) is int and data['sourceRevision'] > 0, '总任务版本无效')
    product = payload.get('product', {})
    require(isinstance(product, dict), '总任务产品须为对象')
    require(all(isinstance(product.get(k), str) and product[k] for k in ('code', 'name', 'unit')), '总任务产品不完整')
    require(isinstance(payload.get('orderNumber'), str) and payload['orderNumber'], '总任务订单不完整')
    for key, limit in [('orderNumber',128),('contractName',255)]:
        require(isinstance(payload.get(key, ''), str) and len(payload.get(key, '')) <= limit, '总任务单头字段过长或格式无效')
    for key, limit in [('code',128),('name',255),('model',500),('unit',32)]:
        require(isinstance(product.get(key, ''), str) and len(product.get(key, '')) <= limit, '总任务产品字段过长或格式无效')
    require(type(payload.get('active')) is bool and isinstance(payload.get('demands'), list), '总任务需求格式无效')
    require(isinstance(payload.get('blockers', []), list) and len(payload.get('blockers', [])) <= 1000
            and all(isinstance(reason, str) and len(reason) <= 2000 for reason in payload.get('blockers', [])), '总任务阻塞原因无效')
    require(isinstance(payload.get('owner', {}), dict), '总任务负责人格式无效')
    require(payload.get('deliveryState') in (None, 'pending', 'received', 'withdrawing'), '总任务投递状态无效')
    require('requiredQuantity' in payload, '总任务需求量字段缺失')
    amount = quantity(payload['requiredQuantity'], positive=False) if payload['requiredQuantity'] is not None else None
    try:
        due = date.fromisoformat(payload['productDueDate']) if payload.get('productDueDate') else None
        confirmed = parse_datetime(payload['confirmedAt'])
    except (KeyError, TypeError, ValueError):
        require(False, '总任务确认日期无效')
    require(confirmed is not None and confirmed.tzinfo is not None, '总任务确认时间须包含时区')
    require(len(payload['demands']) <= 10000, '总任务需求过多')
    seen = set()
    for row in payload['demands']:
        require(isinstance(row, dict) and isinstance(row.get('key'), str) and 0 < len(row['key']) <= 200
                and row['key'] not in seen and row.get('kind') in ('production', 'assembly')
                and type(row.get('finalOutput')) is bool, '总任务需求明细无效或重复')
        seen.add(row['key']); quantity(row.get('quantity'), positive=False)
        require(isinstance(row.get('item'), dict) and all(isinstance(row['item'].get(k), str) and row['item'][k] for k in ('code', 'name', 'unit')), '总任务需求物料不完整')
        require(isinstance(row.get('splitKey', ''), str) and len(row.get('splitKey', '')) <= 128, '需求拆分标识无效')
        require(not row['finalOutput'] or all(row['item'][k] == product[k] for k in ('code','unit')), '最终成品输出须对应总任务产品及单位')
    obj = ProductionMasterTask.objects.select_for_update().filter(**source_identity).first()
    if obj and data['sourceRevision'] < obj.source_version:
        return {'id': str(obj.pk), 'sourceRevision': obj.source_version, 'ignoredOlder': True}
    if obj and data['sourceRevision'] == obj.source_version:
        require(obj.source_signature == data['sourceSignature'], '总任务同版本内容冲突', code='SOURCE_REVISION_CONFLICT', status=409)
        return {'id': str(obj.pk), 'sourceRevision': obj.source_version}
    require(isinstance(data.get('actor', {}), dict), '操作人格式无效')
    actor = str(data.get('actor', {}).get('userId') or 'service:procurement-management')
    require(len(actor) <= 64, '操作人标识过长')
    if obj is None:
        obj = ProductionMasterTask(**source_identity, created_by_user_id=actor)
    if not obj._state.adding and obj.source_version:
        require(not obj.withdrawn or not payload['active'], '已撤回总任务不能由同步自动恢复', code='MASTER_SOURCE_WITHDRAWN', status=409)
    # A new demand snapshot cannot erase already admitted frozen output.
    if not obj._state.adding:
        from .queries import admitted
        commitments = admitted([obj.pk])
        new = {r['key']: r for r in payload['demands']}
        for demand in obj.demands.filter(active=True):
            used = commitments.get((obj.pk, demand.source_key), 0)
            if used:
                row = new.get(demand.source_key)
                require(row and quantity(row['quantity'], positive=False) >= used and row['item'] == demand.item
                        and row['finalOutput'] == demand.final_output, '总任务已有下达内容，不能减少或覆盖冻结需求', status=409)
        require(payload['active'] or not commitments, '仍有有效下达任务，不能撤回总任务', status=409)
        final_commitment = sum((commitments.get((obj.pk, d.source_key), 0) for d in obj.demands.filter(active=True, final_output=True)), 0)
        require(not final_commitment or amount is not None and amount >= final_commitment, '内部生产需求不能小于已下达最终成品数量', status=409)
    obj.order_number, obj.contract_name = payload['orderNumber'], payload.get('contractName', '')
    obj.product_code, obj.product_name, obj.unit = product['code'], product['name'], product['unit']
    obj.product_model = product.get('model', '')
    obj.required_quantity, obj.due_date = amount, due
    obj.confirmed_at = obj.confirmed_at or confirmed
    obj.source_version, obj.source_signature, obj.snapshot, obj.active = data['sourceRevision'], data['sourceSignature'], payload, payload['active']
    obj.progress_checked_at = None
    require(type(payload.get('withdrawn', False)) is bool and not (payload.get('withdrawn') and payload['active']), '总任务撤回状态无效')
    obj.withdrawn = obj.withdrawn or payload.get('withdrawn', False)
    obj.updated_by_user_id = actor; obj.row_version += 1; obj.save()
    ProductionMasterRevision.objects.create(master=obj, source_version=obj.source_version,
        signature=obj.source_signature, snapshot=payload, created_by_user_id=actor)
    obj.demands.exclude(source_key__in=seen).update(active=False)
    for row in payload['demands']:
        ProductionMasterDemand.objects.update_or_create(master=obj, source_key=row['key'], defaults={
            'kind': row['kind'], 'split_key': row.get('splitKey', ''), 'quantity': quantity(row['quantity'], positive=False),
            'item': row['item'], 'final_output': row['finalOutput'], 'active': True, 'created_by_user_id': actor})
    return {'id': str(obj.pk), 'sourceRevision': obj.source_version}


def dispatch(data):
    identity(data)
    try: UUID(str(data['operationId']))
    except (KeyError, ValueError, TypeError): require(False, '总任务操作编号无效')
    with transaction.atomic():
        APSMutex.objects.get_or_create(key='shared')
        APSMutex.objects.select_for_update().get(key='shared')
        return receive('master-tasks', data, lambda: apply(data))


def ensure(key, header, product, actor):
    obj, _ = ProductionMasterTask.objects.get_or_create(**key, defaults={
        'order_number': header['orderNumber'], 'contract_name': header.get('contractName', ''),
        'product_code': product['code'], 'product_name': product['name'], 'product_model': product.get('model', ''),
        'unit': product['unit'], 'created_by_user_id': actor})
    require(not obj.withdrawn, '总任务来源已撤回，不能接收新任务单', code='MASTER_SOURCE_WITHDRAWN', status=409)
    return obj


def demand_key(raw):
    return 'assembly:' + raw.get('splitKey', '') if raw['kind'] == 'assembly' else 'production:' + raw['sourceId']


def link_received(line):
    sheet, raw = line.sheet, line.payload
    key = dict(source_app=sheet.source_app, source_ledger_id=sheet.source_ledger_id,
               source_order_id=sheet.header['taskId'], source_product_id=raw['productId'])
    master = ensure(key, sheet.header, raw['product'], line.created_by_user_id)
    relation, _ = ProductionMasterSheetLine.objects.get_or_create(line=line, defaults={
        'master': master, 'demand_key': demand_key(raw), 'created_by_user_id': line.created_by_user_id})
    require(relation.master_id == master.pk and relation.demand_key == demand_key(raw), '任务单的总任务归属冲突', status=409)
    ProductionMasterTask.objects.filter(pk=master.pk).update(progress_checked_at=None)
    return master


def link_batch(batch):
    raw = batch.binding.payload
    key = dict(source_app='procurement-management', source_ledger_id=raw['ledgerId'],
               source_order_id=raw['taskId'], source_product_id=raw['productId'])
    master = ensure(key, raw, raw['product'], batch.created_by_user_id)
    links = []
    for line in batch.payload['lines']:
        dkey = 'assembly:' + raw.get('splitKey', '') if line['kind'] == 'assembly' else 'production:' + line['sourceLineId']
        for task in line['executions']:
            links.append(ProductionMasterExecution(master=master, task_id=task['id'], batch=batch, demand_key=dkey,
                output_key=str(batch.pk) + ':' + line['sourceLineId'], created_by_user_id=batch.created_by_user_id))
    existing = {str(row.task_id): row for row in ProductionMasterExecution.objects.filter(task_id__in=[row.task_id for row in links])}
    for row in links:
        old = existing.get(str(row.task_id))
        require(not old or (old.master_id == master.pk and old.batch_id == batch.pk and old.output_key == row.output_key
                           and old.demand_key == row.demand_key), '执行任务的总任务归属冲突', status=409)
    ProductionMasterExecution.objects.bulk_create(links, ignore_conflicts=True)
    ProductionMasterTask.objects.filter(pk=master.pk).update(progress_checked_at=None)
