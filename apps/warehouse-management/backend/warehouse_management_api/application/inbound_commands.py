"""Durable, replay-first commands using the existing inbound event journal."""
from functools import wraps

from ..inventory.locking import lock_command
from ..operations.models import InboundOrder, InboundOrderEvent, OutboundOrderEvent, TransferOrderEvent, PurchaseReturnEvent, ProductionRequisitionEvent
from ..companies.scope import validate_payload_company
from .common import get_object
from .contracts import command_key, signature
from .errors import DomainError


def command_event(key, fingerprint, event_type):
    """A token cannot silently change its document, stage, company or contents."""
    for model in (InboundOrderEvent, OutboundOrderEvent, TransferOrderEvent, PurchaseReturnEvent, ProductionRequisitionEvent):
        previous = model.objects.filter(command_token=key).first()
        if previous:
            if model is not InboundOrderEvent or previous.event_type != event_type or previous.command_signature != fingerprint:
                raise DomainError('操作令牌已用于其他批次、单据或内容', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
            return previous
    if InboundOrder.objects.filter(registration_token=key).exists():
        raise DomainError('操作令牌已用于来源登记', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    if InboundOrder.objects.filter(receipt_token=key).exists():
        raise DomainError('操作令牌已用于历史入库记账', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    return None


def run_inbound_command(stage, doc_id, payload, *, actor, version, execute):
    key = command_key(payload['key'])
    lock_command('inbound_command', key)
    doc = get_object(InboundOrder, doc_id, lock=True)
    validate_payload_company(payload, doc)
    fingerprint = signature({'stage': stage, 'id': str(doc.pk), 'actor': actor.user_id,
                             'companyId': str(doc.company_id), 'version': version, 'payload': payload})
    if command_event(key, fingerprint, stage):
        return doc
    result = execute()
    event = result.events.order_by('-pk').first()
    event.event_type, event.command_token, event.command_signature = stage, key, fingerprint
    event.save(update_fields=['event_type', 'command_token', 'command_signature'])
    return result


def inbound_command(stage):
    def decorate(command):
        @wraps(command)
        def execute(doc_id, payload, *, actor, version):
            if not payload.get('key'):
                return command(doc_id, payload, actor=actor, version=version)
            return run_inbound_command(stage, doc_id, payload, actor=actor, version=version,
                                       execute=lambda: command(doc_id, payload, actor=actor, version=version))
        return execute
    return decorate
