"""Versioned, durable progress projection. No network calls inside business locks."""
import logging
from uuid import uuid5
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from ..production_bridge.delivery import enqueue
from ..shared.services import signature
from ..workshops.aps.models import APSMutex
from .models import ProductionMasterTask
from .queries import summaries


def mark_tasks(ids):
    ProductionMasterTask.objects.filter(executions__task_id__in=ids).update(progress_checked_at=None)


@transaction.atomic
def refresh(ident):
    # All task mutations and incoming demand use the same first lock.
    APSMutex.objects.get_or_create(key='shared')
    APSMutex.objects.select_for_update().get(key='shared')
    from ..catalogs.models import Ledger
    from ..workspace import workspace_id
    Ledger.objects.select_for_update().get(pk=workspace_id())
    obj = ProductionMasterTask.objects.select_for_update().prefetch_related('demands').get(pk=ident)
    if obj.source_version:
        from ..access.queries import AccessContext
        row = summaries(AccessContext('service:production-bridge', 'service:production-bridge', False, [], [], 0), [obj])[0]
        fields = ('requiredQuantity', 'producedQuantity', 'storedQuantity', 'productionPercent',
                  'issueState', 'scheduleState', 'executionState', 'completionBasis', 'sourceState',
                  'workshops', 'start', 'end', 'remainingHours', 'riskDetails', 'pendingDemandCount', 'pendingPreparationCount')
        progress = {key: row.get(key) for key in fields}
        progress.update(active=obj.active, sourceRevision=str(obj.source_version))
        digest = signature(progress)
        if digest != obj.progress_digest:
            obj.progress_revision += 1
            obj.progress_digest = digest
            enqueue('master-progress', {**row['source'], 'masterTaskId': str(obj.pk),
                    'revision': obj.progress_revision, 'signature': digest, 'progress': progress},
                    ident=uuid5(obj.pk, 'master-progress:' + str(obj.progress_revision)))
    obj.progress_checked_at = timezone.now()
    obj.save(update_fields=['progress_revision', 'progress_digest', 'progress_checked_at'])


def tick(limit=20):
    ids = list(ProductionMasterTask.objects.order_by(F('progress_checked_at').asc(nulls_first=True), 'id').values_list('pk', flat=True)[:limit])
    for ident in ids:
        try:
            refresh(ident)
        except Exception:
            ProductionMasterTask.objects.filter(pk=ident).update(progress_checked_at=timezone.now())
            logging.getLogger(__name__).exception('总任务进度汇总失败 %s', ident)
