from django.db import transaction
from django.utils import timezone
from ..shared.services import signature
from .models import ProductionReleaseBatch
from .warehouse_bridge import sync_feeding, material_facts
from .delivery import enqueue

def reconcile(limit=20):
    from .cancellation import advance
    import logging
    # Task-sheet withdrawals have their own durable two-phase coordinator.
    # Only legacy batch cancellations carry this state; never advance them twice.
    for ident in ProductionReleaseBatch.objects.filter(status='cancelling', progress_snapshot__has_key='cancellation').values_list('pk',flat=True)[:limit]:
        try:advance(ident)
        except Exception as exc:logging.getLogger(__name__).warning('撤销核对 %s: %s',ident,exc)
    ids=list(ProductionReleaseBatch.objects.exclude(status__in=['cancelling','cancelled']).filter(delivery__status='sent').order_by('updated_at').values_list('id',flat=True)[:limit])
    for ident in ids:
        from ..catalogs.models import Ledger
        ledger_id=ProductionReleaseBatch.objects.values_list('ledger_id',flat=True).get(pk=ident)
        with transaction.atomic():
            Ledger.objects.select_for_update().get(pk=ledger_id)
            batch=ProductionReleaseBatch.objects.select_for_update(of=('self',)).select_related('delivery','intent__product__task','intent__run').get(pk=ident)
            if batch.delivery.status!='sent':continue
            batch.status='accepted'
            sync_feeding(batch)
            facts=material_facts(batch)
            digest=signature(facts)
            if digest!=batch.progress_snapshot.get('materialDigest'):
                revision=batch.progress_snapshot.get('materialRevision',0)+1
                enqueue('materials',{'batchId':str(batch.pk),'revision':revision,'facts':facts})
                batch.progress_snapshot={**batch.progress_snapshot,'materialDigest':digest,'materialRevision':revision}
            batch.save()
