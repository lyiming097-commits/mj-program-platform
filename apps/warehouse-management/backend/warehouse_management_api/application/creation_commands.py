"""Idempotent form creation using existing document event tokens."""
from functools import wraps
from ..operations.models import InboundOrderEvent, OutboundOrderEvent, TransferOrderEvent
from ..companies.scope import validate_payload_company
from ..inventory.locking import lock_command
from .contracts import command_key, signature
from .errors import DomainError

EVENTS = {'inbound_order': InboundOrderEvent, 'outbound_order': OutboundOrderEvent, 'transfer_order': TransferOrderEvent}


def idempotent_creation(relation):
    def decorate(create):
        @wraps(create)
        def execute(payload, *, actor):
            if not payload.get('key'):
                return create(payload, actor=actor)
            key = command_key(payload['key'])
            if relation == 'inbound_order':
                lock_command('inbound_command', key)
            lock_command('manual_document_create', key)
            fingerprint = signature({'kind': relation, 'actor': actor.user_id,
                                     'payload': {k: v for k, v in payload.items() if k != 'key'}})
            for candidate_relation, event_model in EVENTS.items():
                previous = event_model.objects.filter(command_token=key).first()
                if previous:
                    if candidate_relation != relation or previous.event_type != 'create' or previous.command_signature != fingerprint:
                        raise DomainError('创建令牌已用于其他单据或内容', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
                    document = getattr(previous, relation)
                    validate_payload_company(payload, document, required=True)
                    return document
            from ..operations.models import InboundOrder
            if InboundOrder.objects.filter(registration_token=key).exists():
                raise DomainError('创建令牌已用于来源登记', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
            document = create(payload, actor=actor)
            event = document.events.order_by('-pk').first()
            event.event_type = 'create'
            event.command_token = key
            event.command_signature = fingerprint
            event.save(update_fields=['event_type', 'command_token', 'command_signature'])
            return document
        return execute
    return decorate
