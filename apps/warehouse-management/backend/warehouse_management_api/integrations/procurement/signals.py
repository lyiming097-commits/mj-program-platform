"""Domain events are saved after their detail facts and before business commit."""
from django.db.models.signals import post_save
from django.dispatch import receiver

from ...operations.models import InboundOrderEvent, PurchaseReturnEvent
from .outbox import binding_for_receipt, queue_receipts, queue_return


@receiver(post_save, sender=InboundOrderEvent, dispatch_uid='procurement_receipt_outbox')
def receipt_event(sender, instance, created, **kwargs):
    if created:
        from .production.facts import queue_for_receipt
        queue_for_receipt(instance.inbound_order)
        from .finished_inbounds.facts import receipt_event as finished_receipt_event
        finished_receipt_event(instance.inbound_order)
        binding = binding_for_receipt(instance.inbound_order)
        if binding:
            queue_receipts(binding)


@receiver(post_save, sender=PurchaseReturnEvent, dispatch_uid='procurement_return_outbox')
def return_event(sender, instance, created, **kwargs):
    if created:
        queue_return(instance.purchase_return)
