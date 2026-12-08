"""Shared reader retention and bounded, resumable display-history deletion."""
from time import monotonic
from datetime import timedelta
from django.db import connection, transaction
from django.utils import timezone
from .stock_models import WarehouseStockState, WarehouseStockSnapshot, WarehouseStockRow, WarehouseStockPosition, WarehouseStockRefresh
from ..shared.maintenance import BatchDeadline

LOCK_ID = 732091481
_next_scan = 0.0


def publication_lock():
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK_ID])


def retained_ids():
    keep = list(WarehouseStockSnapshot.objects.order_by('-as_of', '-created_at', '-id').values_list('pk', flat=True)[:2])
    current = WarehouseStockState.objects.filter(pk=1).values_list('snapshot_id',flat=True).first()
    if current:
        keep.append(current)
    return keep


def expired_snapshots():
    return WarehouseStockSnapshot.objects.filter(created_at__lt=timezone.now()-timedelta(hours=1)).exclude(pk__in=retained_ids())


def readable(snapshot):
    return bool(snapshot and (snapshot.created_at >= timezone.now()-timedelta(hours=1) or snapshot.pk in retained_ids()))


def cleanup_candidates():
    # A retained generation protects its root. Expired references go first.
    return expired_snapshots().exclude(content_references__isnull=False)


def cleanup_batch(round_deadline, *, batch_size=1000):
    deadline = BatchDeadline(round_deadline)
    with transaction.atomic():
        deadline.arm()
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_try_advisory_xact_lock(%s)', [LOCK_ID])
                if not cursor.fetchone()[0]:
                    return {'state': 'publication_busy'}
        # Recheck the current pointer and references under publish()'s mutex.
        deadline.arm()
        candidate = cleanup_candidates().order_by('content_owner_id', 'created_at', 'id').values_list('pk', flat=True).first()
        if candidate is None:
            return {'state': 'empty'}
        deadline.arm()
        ids = list(WarehouseStockRow.objects.filter(snapshot_id=candidate).order_by('id').values_list('id', flat=True)[:batch_size])
        if ids:
            deadline.arm()
            positions = WarehouseStockPosition.objects.filter(row_id__in=ids)._raw_delete(connection.alias)
            deadline.arm()
            rows = WarehouseStockRow.objects.filter(pk__in=ids)._raw_delete(connection.alias)
            result = {'state': 'progress', 'stockRows': rows, 'stockPositions': positions}
        else:
            deadline.arm()
            WarehouseStockRefresh.objects.filter(snapshot_id=candidate).update(snapshot=None)
            deadline.arm()
            count = WarehouseStockSnapshot.objects.filter(pk=candidate)._raw_delete(connection.alias)
            result = {'state': 'progress', 'stockSnapshots': count}
    # Report only committed batches, including deferred foreign-key checks.
    return result


def cleanup(*, budget=2.0, batch_size=1000):
    """Compatibility entry for targeted snapshot maintenance and regressions."""
    global _next_scan
    if monotonic() < _next_scan:
        return 0
    from ..warehouse_sync.history_cleanup import cleanup_history
    result = cleanup_history(budget=budget, stock_batch_size=batch_size, resources=('stock',))
    if result['skips'].get('stock_empty'):
        _next_scan = monotonic() + 60
    return result['deleted']['stockRows']
