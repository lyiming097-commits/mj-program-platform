"""Service inbox: immutable versions, no stock mutations or supplier conclusions."""
from decimal import Decimal, InvalidOperation
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..shared.errors import require
from ..shared.services import signature, number
from ..purchases.models import PurchaseOrderLine, ReturnRequest
from ..catalogs.models import Ledger
from .models import WarehouseFeedback
from .collaboration_models import WarehousePublication, WarehouseMessage

SERVICE_ACTOR = 'service:warehouse-management'


def quantity(payload, key):
    raw = payload.get(key)
    require(isinstance(raw, str), f'{key}须使用十进制字符串')
    try:
        value = Decimal(raw)
        require(value.is_finite() and value >= 0 and value < Decimal('10000000000000000') and value == value.quantize(Decimal('.000001')), f'{key}数量或精度无效')
        return value
    except (InvalidOperation, ValueError):
        require(False, f'{key}数量无效')


@transaction.atomic
def receive_feedback(message, *, historical_line=None):
    if isinstance(message, dict) and message.get('kind') == 'feeding_ack':
        from ..workshops.feeding_feedback import receive
        return receive(message)
    if isinstance(message, dict) and message.get('kind') in ('production_ack', 'production_fact'):
        from ..workshops.production_feedback import receive
        return receive(message)
    if isinstance(message, dict) and message.get('kind') == 'finished_inbound':
        from .finished_inbounds.feedback import receive
        return receive(message)
    require(isinstance(message, dict), '回执格式无效')
    kind, key, revision, payload = (message.get(k) for k in ('kind', 'key', 'revision', 'payload'))
    require(kind in ('ack', 'receipt', 'return') and isinstance(key, str) and 0 < len(key) <= 160 and isinstance(revision, int) and not isinstance(revision, bool) and 0 < revision < 2**63 and isinstance(payload, dict), '回执身份或版本无效')
    try:
        for field in (('ledgerId',) if historical_line is not None else ('ledgerId', 'orderId') + (('orderLineId',) if kind != 'ack' else ())):
            UUID(str(payload.get(field)))
    except (ValueError, TypeError):
        require(False, '回执账套、采购单或明细ID格式无效')
    # Push and pull serialize on the same ledger before publication/message locks.
    ledger = Ledger.objects.select_for_update(no_key=True).filter(pk=payload.get('ledgerId'), enabled=True).first()
    require(ledger is not None, '回执账套无效', status=409)
    publication = None if historical_line is not None else WarehousePublication.objects.select_for_update().filter(order_id=payload.get('orderId'), ledger=ledger).first()
    if historical_line is not None:
        from types import SimpleNamespace
        require(historical_line.ledger_id == ledger.pk, '历史明细与账套不一致', status=409)
        publication = SimpleNamespace(order=historical_line.order, order_id=historical_line.order_id,
            warehouse_company_id=str(payload.get('companyId')), line_ids=[str(historical_line.pk)])
    require(publication is not None, '回执必须关联已发布或显式映射的同账套采购单', status=409)
    require(str(payload.get('companyId', '')).isdigit(), '回执缺少明确仓储公司')
    require(not publication.warehouse_company_id or publication.warehouse_company_id == str(payload['companyId']), '回执公司与原绑定不一致', status=409)
    digest = signature(payload)
    previous = WarehouseMessage.objects.filter(kind=kind, source_key=key, source_revision=revision).first()
    if previous:
        require(previous.content_signature == digest, '同版本回执内容冲突', code='SNAPSHOT_CONFLICT', status=409)
        return {'result':'replayed'}
    latest = WarehouseMessage.objects.filter(kind=kind, source_key=key).order_by('-source_revision').first()
    if latest and latest.source_revision > revision:
        return {'result':'ignoredOlder'}
    if kind == 'ack':
        require(key == str(publication.order_id), '来源确认身份不一致')
        require(payload.get('status') in ('ready', 'blocked'), '来源确认状态无效')
        WarehousePublication.objects.filter(pk=publication.pk).update(sync_status=payload['status'], sync_error=str(payload.get('error', ''))[:2000],
            synced_at=timezone.now(), warehouse_company_id=str(payload['companyId']))
    else:
        line = historical_line or PurchaseOrderLine.objects.filter(pk=payload.get('orderLineId'), order=publication.order).first()
        require(line is not None and str(line.pk) in publication.line_ids, '回执明细未下推或不属于来源', status=409)
        require(publication.warehouse_company_id == str(payload['companyId']), '请先确认来源同步的公司归属', status=409)
        if kind == 'receipt':
            require(historical_line is not None or key == str(line.pk), '累计回执身份不一致')
            _receipt(publication, line, payload, revision)
        else:
            require(historical_line is not None or key == str(payload.get('returnLineId')), '退货身份不一致')
            _return(publication, line, payload)
    WarehouseMessage.objects.create(kind=kind, source_key=key, source_revision=revision, content_signature=digest, payload=payload, created_by_user_id=SERVICE_ACTOR)
    return {'result':'applied'}


def _receipt(publication, line, payload, revision):
    values = {key:quantity(payload, key) for key in ('registeredQuantity','receivedQuantity','inspectedQuantity','acceptedQuantity','rejectedQuantity','postedQuantity','returnedPostedQuantity','returnedUnpostedQuantity')}
    received, inspected, accepted, rejected, posted, returned = (values[k] for k in ('receivedQuantity','inspectedQuantity','acceptedQuantity','rejectedQuantity','postedQuantity','returnedPostedQuantity'))
    required = publication.order.kind == 'purchase'
    require(received <= values['registeredQuantity'] and posted <= received and returned <= posted, '收货与入库累计数量不一致')
    if required:
        require(accepted + rejected == inspected <= received and posted <= accepted and values['returnedUnpostedQuantity'] <= rejected, '质检与入库累计数量不一致')
    else:
        require(inspected == accepted == rejected == values['returnedUnpostedQuantity'] == 0, '委外不得伪造质检事实')
    stamp = parse_datetime(str(payload.get('asOf', '')))
    require(stamp is not None and timezone.is_aware(stamp), '回执时间须包含时区')
    current = WarehouseFeedback.objects.filter(order_line=line, is_current=True).first()
    require(not current or current.source_app == 'warehouse-management' and stamp >= current.as_of and revision > current.source_revision, '回执来源、版本或时间冲突', status=409)
    WarehouseFeedback.objects.filter(order_line=line, is_current=True).update(is_current=False)
    net = posted - returned
    status = 'completed' if net >= line.quantity else 'partial' if received else 'pending'
    WarehouseFeedback.objects.create(ledger_id=line.ledger_id, order_line=line, kind='purchase_receipt', source_app='warehouse-management',
        external_id=str(line.pk), source_revision=revision, received_quantity=received, inspected_quantity=inspected, qualified_quantity=net,
        abnormal_quantity=rejected, inspection_required=required, status=status, as_of=stamp, source_snapshot=payload, created_by_user_id=SERVICE_ACTOR)

    from types import SimpleNamespace
    from ..settings.timing import receipt_event
    facts = list(WarehouseFeedback.objects.filter(order_line__order=publication.order, is_current=True))
    receipt_event(publication.order, SimpleNamespace(user_id=SERVICE_ACTOR),
                  received=sum(row.received_quantity for row in facts), inspected=sum(row.inspected_quantity for row in facts),
                  qualified=sum(row.qualified_quantity for row in facts),
                  required=sum(row.quantity for row in publication.order.lines.all()))
    from ..tasks.flow_timing_events import sync_related
    sync_related(SimpleNamespace(user_id=SERVICE_ACTOR), publication.order, entered=("purchase",))


def _return(publication, line, payload):
    require(publication.order.kind == 'purchase', '当前协同仅支持普通采购退货')
    require(payload.get('returnType') in ('未入库不合格', '入库后退货') and payload.get('status') in ('待下推', '已下推', '已退回', '已撤销', '已作废'), '退货类型或状态无效')
    amount = quantity(payload, 'quantity')
    require(amount > 0, '退货数量必须为正')
    fact = WarehouseFeedback.objects.filter(order_line=line, is_current=True, source_app='warehouse-management').first()
    require(fact is not None, '请先同步原收货回执', status=409)
    current = ReturnRequest.objects.filter(warehouse_return_line_id=str(payload['returnLineId'])).first()
    if current:
        require(current.order_line_id == line.pk and current.quantity == amount and current.warehouse_return_snapshot.get('returnType', payload['returnType']) == payload['returnType'], '已有退货来源与数量不可更改', status=409)
        current.warehouse_return_snapshot = payload
        current.updated_by_user_id = SERVICE_ACTOR
        current.row_version += 1
        current.save()
        return
    require(payload['status'] in ('已下推', '已退回'), '仓储退货尚未下推采购，不创建供应商跟进申请',
            code='WAREHOUSE_RETURN_NOT_RELEASED', status=409)
    limit = Decimal(fact.source_snapshot.get('rejectedQuantity', '0')) if payload['returnType'] == '未入库不合格' else Decimal(fact.source_snapshot.get('postedQuantity', '0'))
    used = sum((x.quantity for x in ReturnRequest.objects.filter(order_line=line).exclude(status='cancelled') if x.warehouse_return_snapshot.get('returnType', '未入库不合格') == payload['returnType']), Decimal(0))
    require(amount + used <= limit, '退货超过原收货可退额度', status=409)
    ReturnRequest.objects.create(ledger=line.ledger, order=line.order, order_line=line, warehouse_feedback=fact,
        number=number('TH'), quantity=amount, reason=str(payload.get('reason') or '仓储退货')[:255],
        source_snapshot={'warehouse':str(fact.pk)}, warehouse_return_line_id=str(payload['returnLineId']), warehouse_return_snapshot=payload, created_by_user_id=SERVICE_ACTOR)
