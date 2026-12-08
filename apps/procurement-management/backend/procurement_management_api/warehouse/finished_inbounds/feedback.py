"""Apply immutable warehouse facts without relying on notes or material names."""
from django.db import transaction
from django.db.models import Q
from ...catalogs.models import Ledger
from ...shared.errors import require
from ...shared.services import signature
from ...warehouse_sync.handlers import inbox, remember, stamp
from ..feedback import quantity
from .models import FinishedInboundDispatch
from .projection import aggregate

KIND = 'finished_inbound'


@transaction.atomic
def receive(message):
    require(isinstance(message, dict) and message.get('kind') == KIND, '成品入库回执类型无效')
    payload = message.get('payload')
    require(isinstance(payload, dict), '成品入库回执内容无效')
    ledger = Ledger.objects.select_for_update(no_key=True).filter(pk=payload.get('ledgerId')).first()
    require(ledger, '回执账套无效', status=409)
    dispatch = FinishedInboundDispatch.objects.select_for_update(of=('self',)).select_related(
        'registration__task_product', 'assembly_target__task_product').filter(ledger=ledger).filter(
        Q(registration_id=payload.get('registrationId')) | Q(assembly_completion_id=payload.get('registrationId'))).first()
    require(dispatch, '回执没有对应的成品入库下推登记', status=409)
    source = dispatch.payload
    require(payload.get('contentSignature') == signature(source), '回执与下推快照不一致', status=409)
    require(message.get('key') == 'finished-inbound:' + str(dispatch.source_id), '回执身份不一致')
    require(all(str(payload.get(key)) == str(source.get(key))
                for key in ('ledgerId', 'companyId', 'warehouseId', 'registrationId', 'taskId', 'productId', 'splitKey')),
            '回执公司、仓库或采购登记关联不一致', status=409)
    require(payload.get('itemId') == source['item']['itemId'] and payload.get('code') == source['item']['code']
            and payload.get('unit') == source['item']['unit'], '回执产品或单位不一致', status=409)
    require(str(payload.get('documentId', '')).isdigit() and bool(payload.get('documentNumber')), '回执缺少仓储单据')
    require(not dispatch.result or dispatch.result.get('documentId') == payload['documentId'], '登记已有其他仓储单据，不可改绑', status=409)
    require(isinstance(payload.get('documents'), list) and all(isinstance(doc, dict)
        and str(doc.get('id')) == payload['documentId'] and str(doc.get('warehouseId')) == source['warehouseId']
        for doc in payload['documents']), '回执明细不属于下推的单据或仓库', status=409)
    received, posted = quantity(payload, 'receivedQuantity'), quantity(payload, 'postedQuantity')
    require(posted <= received, '实际入库数量不能超过实收数量')
    if dispatch.assembly_completion_id:
        from decimal import Decimal
        require(received <= Decimal(source['quantity']), '装配入库数量超过本次完成数量', status=409)
    stamp(payload)
    replay = inbox(message)
    if replay:
        return {'result': replay}
    if dispatch.assembly_completion_id:
        legacy = not payload.get('productionTaskId') and payload.get('inboundType') in (None, '其他入库')
        if legacy and dispatch.result.get('documentId') == payload['documentId'] and received == posted == 0:
            # Acknowledge already-known old drafts without letting them advance
            # progress or block delivery of the later corrected production fact.
            from ..collaboration_models import WarehouseMessage
            WarehouseMessage.objects.create(kind=KIND, source_key=message['key'], source_revision=message['revision'],
                content_signature=signature(payload), payload=payload, created_by_user_id='service:warehouse-management')
            return {'result': 'ignoredLegacyDraft'}
        from ...assembly.inbound_contract import validate_production_inbound
        validate_production_inbound(payload)
    from ...warehouse_sync.models import WarehouseExternalFact
    previous = WarehouseExternalFact.objects.filter(kind=KIND, source_key=message['key']).first()
    require(not previous or stamp(payload) >= stamp(previous.payload), '回执时间不能倒退', status=409)
    # Keep inbox signatures byte-for-byte; the local allocation is projection metadata.
    product = dispatch.task_product
    remember(message, ledger.pk, 'assembly_product', product.pk)
    WarehouseExternalFact.objects.filter(kind=KIND, source_key=message['key']).update(
        payload={**payload, 'allocationQuantity': source['quantity']})
    dispatch.status, dispatch.error, dispatch.result = 'succeeded', '', payload
    dispatch.lease_until, dispatch.next_attempt_at = None, None
    dispatch.save()
    aggregate(product)
    return {'result': 'applied'}
