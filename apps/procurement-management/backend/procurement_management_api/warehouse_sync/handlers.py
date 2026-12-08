from decimal import Decimal
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..shared.errors import require
from ..shared.services import signature
from ..warehouse.collaboration_models import WarehouseMessage, WarehousePublication
from ..warehouse.feedback import receive_feedback, quantity
from ..warehouse.models import WarehouseFeedback
from ..inventory.models import InventorySnapshot
from ..production.models import ProductionLine
from ..tasks.models import ProcurementTask
from .models import WarehouseExternalFact, WarehouseObjectBinding
from .associations import resolve, material_for, validate_target, source_key

ACTOR = 'service:procurement-warehouse-sync'


def stamp(payload):
    value = parse_datetime(str(payload.get('asOf', '')))
    require(value is not None and timezone.is_aware(value), '仓储事实时间必须包含时区')
    return value


def message_identity(message):
    kind, key, rev, payload = (message.get(x) for x in ('kind', 'key', 'revision', 'payload'))
    require(isinstance(kind, str) and isinstance(key, str) and 0 < len(key) <= 160 and
            type(rev) is int and 0 < rev < 2**63 and isinstance(payload, dict), '仓储事实身份或版本无效')
    return kind, key, rev, payload


def inbox(message):
    kind, key, rev, payload = message_identity(message)
    digest = signature(payload)
    existing = WarehouseMessage.objects.filter(kind=kind, source_key=key, source_revision=rev).first()
    if existing:
        require(existing.content_signature == digest, '同版本仓储事实内容冲突', code='SNAPSHOT_CONFLICT', status=409)
        return 'replayed'
    latest = WarehouseMessage.objects.filter(kind=kind, source_key=key).order_by('-source_revision').first()
    if latest and latest.source_revision > rev:
        return 'ignoredOlder'
    return None


def remember(message, ledger_id, target_kind, target_id, *, record_message=True):
    previous = WarehouseExternalFact.objects.filter(kind=message['kind'], source_key=message['key']).first()
    require(not previous or previous.ledger_id == ledger_id and previous.target_kind == target_kind and previous.target_id == target_id,
            '仓储事实已有目标关联，不可自动改绑', code='BINDING_CONFLICT', status=409)
    if record_message:
        WarehouseMessage.objects.create(kind=message['kind'], source_key=message['key'], source_revision=message['revision'],
            content_signature=signature(message['payload']), payload=message['payload'], created_by_user_id=ACTOR)
    WarehouseExternalFact.objects.update_or_create(kind=message['kind'], source_key=message['key'], defaults={
        'ledger_id': ledger_id, 'source_revision': message['revision'], 'target_kind': target_kind,
        'target_id': target_id, 'payload': message['payload'], 'created_by_user_id': ACTOR, 'updated_by_user_id': ACTOR})


def apply_inventory(ledger_id, message, materials):
    payload = message['payload']
    item = material_for(ledger_id, payload, materials)
    values = {x: quantity(payload, x) for x in ('qualifiedOnHand', 'reservedQuantity', 'pendingInspectionQuantity')}
    require(values['reservedQuantity'] <= values['qualifiedOnHand'], '仓储锁定量不能超过合格现存量')
    filters = {'ledger_id': ledger_id, 'item': item, 'source_app': 'warehouse-management',
               'warehouse_external_id': str(payload['warehouseId'])}
    current = InventorySnapshot.objects.filter(**filters, is_current=True).first()
    require(not current or stamp(payload) >= current.as_of and message['revision'] > current.source_revision,
            '库存版本或时间与现有权威事实冲突', code='SNAPSHOT_CONFLICT', status=409)
    InventorySnapshot.objects.filter(**filters, is_current=True).update(is_current=False)
    InventorySnapshot.objects.create(**filters, warehouse_name=payload['warehouseName'], source_revision=message['revision'],
        qualified_on_hand=values['qualifiedOnHand'], reserved_quantity=values['reservedQuantity'],
        business_reserved_quantity=quantity(payload, 'businessReservedQuantity') if 'businessReservedQuantity' in payload else 0,
        available_quantity=quantity(payload, 'availableQuantity') if 'availableQuantity' in payload else None,
        pending_inspection_quantity=values['pendingInspectionQuantity'], as_of=stamp(payload), created_by_user_id=ACTOR)
    remember(message, ledger_id, 'material', item.pk)


def reuse_inventory(ledger_id, message, materials):
    """Reactivate an unchanged snapshot when its warehouse re-enters allowed scope."""
    latest = WarehouseExternalFact.objects.filter(kind='inventory', source_key=message['key'], ledger_id=ledger_id).first()
    if not latest or latest.source_revision != message['revision']:
        return  # A replay of an older known version must never reactivate old stock.
    item = material_for(ledger_id, message['payload'], materials)
    require(latest.target_kind == 'material' and latest.target_id == item.pk,
        '仓储事实已有目标关联，不可自动改绑', code='BINDING_CONFLICT', status=409)
    filters = {'ledger_id':ledger_id, 'item':item, 'source_app':'warehouse-management',
        'warehouse_external_id':str(message['payload']['warehouseId'])}
    if not InventorySnapshot.objects.filter(**filters, is_current=True).exists():
        InventorySnapshot.objects.filter(**filters, source_revision=message['revision']).update(
            is_current=True, updated_by_user_id=ACTOR, updated_at=timezone.now())


def apply_purchase(ledger_id, message, materials):
    payload = message['payload']
    source = message.get('source', payload)
    item = material_for(ledger_id, source, materials)
    line = resolve(ledger_id, str(payload['companyId']), 'purchase_line', source_key(source), source.get('sourceLineId'))
    validate_target(line, item, source)
    require(line.order.status == 'ordered', '历史仓储回执只能关联已下单采购', status=409)
    if payload.get('orderId'):
        require(str(line.order_id) == str(payload['orderId']) and str(line.pk) == str(payload.get('orderLineId')),
                '发布来源与采购行不一致', status=409)
        publication = WarehousePublication.objects.select_for_update().filter(order=line.order, ledger_id=ledger_id).first()
        require(publication is not None and str(line.pk) in publication.line_ids, '采购来源尚未发布', status=409)
        require(not publication.warehouse_company_id or publication.warehouse_company_id == str(payload['companyId']), '仓储公司绑定冲突', status=409)
        if not publication.warehouse_company_id:
            publication.warehouse_company_id = str(payload['companyId'])
            publication.save(update_fields=['warehouse_company_id', 'updated_at'])
        result = receive_feedback(message)['result']
        remember(message, ledger_id, 'purchase_line', line.pk, record_message=False)
        return result
    # Keep the remote payload byte-for-byte for inbox signatures. Local associations
    # are passed separately so a later push can use exactly the same version.
    if message['kind'] == 'return':
        binding = WarehouseObjectBinding.objects.filter(ledger_id=ledger_id, company_id=str(payload['companyId']),
            kind='return_line', external_id=message['key']).first()
        if binding:
            from ..purchases.models import ReturnRequest
            target = ReturnRequest.objects.select_for_update().get(pk=binding.target_id, ledger_id=ledger_id)
            require(target.order_line_id == line.pk and target.quantity == quantity(payload, 'quantity') and
                    target.warehouse_return_line_id in ('', str(payload['returnLineId'])), '历史退货绑定冲突', status=409)
            target.warehouse_return_line_id = str(payload['returnLineId'])
            target.save(update_fields=['warehouse_return_line_id', 'updated_at'])
    result = receive_feedback(message, historical_line=line)['result']
    remember(message, ledger_id, 'purchase_line', line.pk, record_message=False)
    return result


def apply_execution(ledger_id, message, materials):
    payload = message['payload']
    item = material_for(ledger_id, payload, materials)
    if message['kind'] == 'issue':
        target_kind = 'finished_product'
        target = resolve(ledger_id, str(payload['companyId']), target_kind, message['key'], payload.get('sourceLineId'))
        quantity(payload, 'issuedQuantity')
        require(target.task.received_at, '未接收采购任务不能形成交付事实', status=409)
    else:
        try:
            target = resolve(ledger_id, str(payload['companyId']), 'production_line', message['key'], payload.get('sourceLineId'))
            target_kind = 'production_line'
        except Exception as exc:
            if getattr(exc, 'code', '') != 'UNBOUND_RECORD':
                raise
            target_kind = 'assembly_product'
            target = resolve(ledger_id, str(payload['companyId']), target_kind, message['key'], payload.get('sourceLineId'))
        received, posted = quantity(payload, 'receivedQuantity'), quantity(payload, 'postedQuantity')
        require(posted <= received, '成品入库不能超过实际收货')
        if target_kind == 'production_line':
            require(target.order.status != 'draft', '生产草稿不能接收入库事实', status=409)
    validate_target(target, item, payload)
    remember(message, ledger_id, target_kind, target.pk)
    if target_kind == 'assembly_product':
        from ..warehouse.finished_inbounds.projection import aggregate
        aggregate(target)
        return
    facts = list(WarehouseExternalFact.objects.filter(ledger_id=ledger_id, target_kind=target_kind, target_id=target.pk, kind=message['kind']))
    received_key = 'issuedQuantity' if message['kind'] == 'issue' else 'receivedQuantity'
    qualified_key = 'issuedQuantity' if message['kind'] == 'issue' else 'postedQuantity'
    received = sum((quantity(x.payload, received_key) for x in facts), Decimal(0))
    qualified = sum((quantity(x.payload, qualified_key) for x in facts), Decimal(0))
    as_of = max(stamp(x.payload) for x in facts)
    kind = 'finished_issue' if message['kind'] == 'issue' else 'production_receipt' if target_kind == 'production_line' else 'finished_receipt'
    filters = {'production_line': target} if target_kind == 'production_line' else {'task_product': target}
    current = WarehouseFeedback.objects.filter(**filters, kind=kind, is_current=True).first()
    require(not current or current.source_app == 'warehouse-management' and as_of >= current.as_of, '执行事实权威来源或时间冲突', status=409)
    WarehouseFeedback.objects.filter(**filters, kind=kind, is_current=True).update(is_current=False)
    revision = current.source_revision + 1 if current else 1
    feedback = WarehouseFeedback.objects.create(ledger_id=ledger_id, **filters, kind=kind, source_app='warehouse-management',
        external_id=str(target.pk), source_revision=revision, received_quantity=received, qualified_quantity=qualified,
        inspected_quantity=0, abnormal_quantity=0, inspection_required=False,
        status='completed' if qualified >= target.quantity else 'partial' if received else 'pending', as_of=as_of,
        source_snapshot={'facts': [x.payload for x in facts]}, created_by_user_id=ACTOR)
    if target_kind == 'production_line':
        # Warehouse does not invent workshop completion. Keep the external fact even
        # when it is ahead of workshop reporting; do not change completed_quantity.
        ProductionLine.objects.filter(pk=target.pk).update(qualified_quantity=qualified, updated_by_user_id=ACTOR,
            updated_at=timezone.now(), row_version=target.row_version+1)
    elif message['kind'] == 'issue':
        task = ProcurementTask.objects.select_for_update().get(pk=target.task_id)
        products = list(task.products.all())
        current_issues = {x.task_product_id: x for x in WarehouseFeedback.objects.filter(task_product__in=products, kind='finished_issue', is_current=True)}
        delivered = bool(products) and all(p.pk in current_issues and current_issues[p.pk].qualified_quantity >= p.quantity for p in products)
        task.delivered_at = max(x.as_of for x in current_issues.values()) if delivered else None
        task.updated_by_user_id = ACTOR
        task.row_version += 1
        task.save()

    from types import SimpleNamespace
    from ..tasks.flow_timing_events import sync_warehouse
    sync_warehouse(SimpleNamespace(user_id=ACTOR), feedback)


def validate_message_scope(ledger_id, company_id, message, warehouses):
    payload = message.get('payload', {})
    require(str(payload.get('ledgerId')) == str(ledger_id) and str(payload.get('companyId')) == company_id,
            '仓储事实超出账套或公司绑定', status=409)
    if message.get('kind') in ('ack', 'production_ack'):
        return
    stamp(payload)
    require(all(str(x.get('warehouseId')) in warehouses for x in payload.get('documents', [])) and
            ('warehouseId' not in payload or str(payload['warehouseId']) in warehouses), '仓储事实超出允许仓库', status=409)


def apply_message(ledger_id, company_id, message, materials, warehouses):
    validate_message_scope(ledger_id, company_id, message, warehouses)
    payload = message.get('payload', {})
    if message.get('kind') in ('production_ack', 'production_fact'):
        from ..workshops.production_feedback import receive
        return receive(message)['result']
    if message.get('kind') == 'finished_inbound':
        from ..warehouse.finished_inbounds.feedback import receive
        return receive(message)['result']
    if message.get('kind') == 'ack':
        return receive_feedback(message)['result']
    replay = inbox(message)
    if replay:
        if replay == 'replayed' and message['kind'] == 'inventory':
            reuse_inventory(ledger_id, message, materials)
        return replay
    if message['kind'] == 'inventory':
        apply_inventory(ledger_id, message, materials)
    elif message['kind'] in ('receipt', 'return') and ('orderId' in payload or payload.get('sourceType') in ('purchase', 'outsource')):
        return apply_purchase(ledger_id, message, materials)
    elif message['kind'] == 'issue' or message['kind'] == 'receipt' and payload.get('sourceType') == 'production':
        apply_execution(ledger_id, message, materials)
    else:
        require(False, '仓储事实类型无效')
    return 'applied'
