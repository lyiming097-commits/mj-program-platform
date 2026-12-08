"""Persist batch receipts in existing event journals, including replay identities."""
from ...inventory.locking import lock_command
from ...operations.models import (InboundOrder, InboundOrderEvent, OutboundOrder, OutboundOrderEvent,
                                 ProductionRequisitionEvent, TransferOrder, TransferOrderEvent, PurchaseReturnEvent)
from ..common import record_event
from ..contracts import signature
from ..errors import DomainError

EVENTS = ((InboundOrderEvent, 'inbound_order'), (OutboundOrderEvent, 'outbound_order'),
          (ProductionRequisitionEvent, 'requisition'), (TransferOrderEvent, 'transfer_order'),
          (PurchaseReturnEvent, 'purchase_return'))
# Acquire the existing single-document command locks before the company row.
# A concurrent single command using the same token must never hold a token lock
# while waiting for a company row held by its batch counterpart.
LOCK_NAMES = ('outbound_batch', 'manual_document_create', 'outbound_post', 'requisition_post',
              'transfer_approve', 'transfer_prepare', 'transfer_dispatch', 'transfer_arrive', 'transfer_receive')


def lock_tokens(keys):
    for key in sorted(keys, key=str):
        for namespace in LOCK_NAMES:
            lock_command(namespace, key)


def fingerprint(payload, actor, *, item=None):
    content = payload if item is None else {
        'key': payload['key'], 'companyId': payload['companyId'], 'type': payload['type'],
        'stage': payload['stage'], 'item': item}
    if item is not None and 'zeroCostConfirmed' in payload:
        content['zeroCostConfirmed'] = payload['zeroCostConfirmed']
    return signature({'actor': actor.user_id, 'batch': content})


def previous(key, digest, event_type, model):
    for event_model, relation in EVENTS:
        event = event_model.objects.filter(command_token=key).first()
        if event:
            if event_model is not model or event.event_type != event_type or event.command_signature != digest:
                raise DomainError('操作令牌已用于其他批次、单据、阶段或内容', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
            return getattr(event, relation)
    used = (InboundOrder.objects.filter(registration_token=key).exists()
            or InboundOrder.objects.filter(receipt_token=key).exists()
            or OutboundOrder.objects.filter(receipt_token=key).exists())
    used = used or any(TransferOrder.objects.filter(**{field: key}).exists() for field in
                       ('approval_token', 'preparation_token', 'dispatch_token', 'arrival_token', 'receive_token'))
    if used:
        raise DomainError('操作令牌已用于其他业务记账', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    return None


def stamp(document, model, relation, key, digest, stage, actor, *, batch=False, count=0):
    event_type = ('ob_batch_' if batch else 'ob_item_') + stage
    if batch:
        event = record_event(model, relation, document, actor,
                             f'批量办理已提交：{count} 张单据，整批成功', event_type=event_type)
    else:
        event = document.events.order_by('-pk').first()
        if event is None:
            raise DomainError('未生成业务处理记录', code='MISSING_COMMAND_EVENT', status_code=409)
        event.event_type = event_type
    event.command_token, event.command_signature = key, digest
    event.save(update_fields=['event_type', 'command_token', 'command_signature'])
