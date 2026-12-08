"""Printing is an audited request, never an inventory command or proof of paper output."""
from django.db import transaction
from django.db.models import Count, Max
from ..operations.models import (InboundOrder, InboundOrderEvent, OutboundOrder, OutboundOrderEvent,
    TransferOrder, TransferOrderEvent, ProductionRequisition, ProductionRequisitionEvent,
    PurchaseReturn, PurchaseReturnEvent)
from ..companies.scope import validate_payload_company
from ..inventory.locking import lock_command
from .common import get_object, check_version, record_event
from .contracts import command_key, signature, assert_version
from .errors import DomainError

PRINTABLE = {
    'inboundorder': (InboundOrder, InboundOrderEvent, 'inbound_order'),
    'outboundorder': (OutboundOrder, OutboundOrderEvent, 'outbound_order'),
    'transferorder': (TransferOrder, TransferOrderEvent, 'transfer_order'),
    'productionrequisition': (ProductionRequisition, ProductionRequisitionEvent, 'requisition'),
    'purchasereturn': (PurchaseReturn, PurchaseReturnEvent, 'purchase_return'),
}


def print_summary(doc):
    cached=getattr(doc, '_prefetched_objects_cache', {}).get('events')
    if cached is not None:
        prints=[event for event in cached if event.event_type == 'print']
        result={'count':len(prints),'last':max((event.occurred_at for event in prints), default=None)}
    else:
        result = doc.events.filter(event_type='print').aggregate(count=Count('pk'), last=Max('occurred_at'))
    return {'printCount': (getattr(doc, 'source_print_count', None) or 0) + result['count'],
            'lastPrintedAt': result['last'].isoformat() if result['last'] else None}


@transaction.atomic
def record_document_print(kind, ident, payload, *, actor):
    if kind not in PRINTABLE:
        raise DomainError('此类记录不支持单据打印', code='INVALID_OPERATION')
    model, event_model, relation = PRINTABLE[kind]
    key = command_key(payload.get('key'))
    # A shared lock also catches a token accidentally reused across document kinds.
    lock_command('document_print', key)
    if kind == 'transferorder':
        from .transfer_posting import locked_transfer
        doc = locked_transfer(ident, payload.get('companyId'), 'print')
    else:
        doc = get_object(model, ident, lock=True)
    validate_payload_company(payload, doc, required=True)
    fingerprint = signature({'kind': kind, 'id': str(doc.pk), 'companyId': str(payload['companyId']),
        'version': payload.get('version'), 'actor': actor.user_id})
    for _, candidate, _ in PRINTABLE.values():
        existing = candidate.objects.filter(command_token=key).first()
        if existing:
            if existing.event_type != 'print' or existing.command_signature != fingerprint:
                raise DomainError('打印令牌已用于其他记录或内容', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
            return doc
    if kind == 'productionrequisition':
        assert_version(str(doc.revision), payload.get('version'))
    else:
        check_version(doc, payload.get('version'))
    event = record_event(event_model, relation, doc, actor, '已发起单据打印（不代表纸张已输出）',
        before=doc.status, after=doc.status, event_type='print')
    event.command_token = key
    event.command_signature = fingerprint
    event.save(update_fields=['command_token', 'command_signature'])
    # Deliberately do not save the document: printing must not invalidate business drafts.
    return doc
