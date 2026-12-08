"""Append immutable facts in the business transaction; transport is a worker concern."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ...application.contracts import signature
from ...inventory.locking import lock_command
from ...operations.models import InboundOrderLine, PurchaseReturnLine
from .models import ProcurementOutbox, ProcurementSourceBinding


@transaction.atomic
def enqueue(connection, kind, key, payload, *, for_delivery=True):
    lock_command('procurement_feedback', f'{kind}:{key}')
    digest = signature(payload)
    previous = ProcurementOutbox.objects.filter(kind=kind, source_key=key).order_by('-revision').first()
    if previous and previous.content_signature == digest and (kind not in ('receipt', 'return', 'finished_inbound', 'production_fact') or previous.payload.get('asOf')):
        if for_delivery and previous.status == 'exported':
            previous.status = 'pending'
            previous.save(update_fields=['status'])
        return previous
    return ProcurementOutbox.objects.create(connection=connection, kind=kind, source_key=key,
        revision=previous.revision + 1 if previous else 1, content_signature=digest,
        status='pending' if for_delivery else 'exported',
        payload={**payload, **({'asOf': timezone.now().isoformat()} if kind in ('receipt', 'return', 'finished_inbound', 'production_fact') else {})})


def binding_for_receipt(doc):
    if doc.purchase_order_id:
        return ProcurementSourceBinding.objects.filter(purchase_order_id=doc.purchase_order_id).select_related('connection').first()
    if doc.outsourced_order_id:
        return ProcurementSourceBinding.objects.filter(outsourced_order_id=doc.outsourced_order_id).select_related('connection').first()
    return None


def common_payload(binding):
    return {'orderId': str(binding.order_id), 'ledgerId': str(binding.connection.ledger_id),
            'companyId': str(binding.connection.company_id)}


def queue_receipts(binding):
    """Gross posted and actual returns stay separate, including replenishment receipts."""
    field = 'purchase_order_line' if binding.purchase_order_id else 'outsourced_order_line'
    parent = binding.purchase_order if binding.purchase_order_id else binding.outsourced_order
    if parent is None:
        return
    from .read_api.projections import receipt_payload
    for source_line in parent.lines.order_by('pk'):
        # Receiving permissions may change; already committed contract facts remain.
        rows = list(InboundOrderLine.objects.filter(**{field: source_line}).select_related('inbound_order'))
        enqueue(binding.connection, 'receipt', source_line.source_line_id,
            {**common_payload(binding), 'orderLineId': source_line.source_line_id,
             **receipt_payload(rows, inspection=bool(binding.purchase_order_id))})


def queue_return(doc):
    binding = ProcurementSourceBinding.objects.filter(purchase_order_id=doc.purchase_order_id).select_related('connection').first()
    if not binding:
        return
    queue_receipts(binding)
    for row in doc.lines.select_related('original_inbound_line__purchase_order_line').order_by('pk'):
        if doc.status not in ('已下推', '已退回') and not ProcurementOutbox.objects.filter(
                connection=binding.connection, kind='return', source_key=str(row.pk)).exists():
            continue
        from .read_api.projections import return_payload
        enqueue(binding.connection, 'return', str(row.pk), return_payload(row, common_payload(binding)))
