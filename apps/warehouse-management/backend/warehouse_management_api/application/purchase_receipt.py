from django.db import transaction
from .errors import DomainError, command_context
from .common import get_object
from ..source_documents.models import PurchaseOrder
from .source_receiving import register_receiving


def receive_purchase(order_id,payload,*,actor,key):
    return register_receiving('purchase',order_id,payload,actor=actor,key=key)


@transaction.atomic
def receive_purchases(payload, *, actor):
    from .batch_inbound.registration import receive_sources
    return receive_sources('purchase',payload,actor=actor)
