"""Bounded history maintenance; never delete authoritative warehouse facts."""
import logging
import os
import math
from threading import Lock
from time import monotonic
from datetime import timedelta

from django.db import connection, transaction, DatabaseError
from django.db.models import Q, Count, Min
from django.utils import timezone

from ..inventory import stock_retention
from ..shared.maintenance import BatchDeadline, MaintenanceDeadlineExceeded, database_error_code
from .models import WarehouseSyncRun, WarehouseSyncPage

logger = logging.getLogger(__name__)
CLEANUP_LOCK_ID = 732091482
INTERVAL_SECONDS = 300
DEFAULT_BUDGET_SECONDS = 20
_process_lock = Lock()
_stalled_rounds = 0


def terminal_candidates(now=None):
    now = now or timezone.now()
    return WarehouseSyncRun.objects.filter(
        Q(status='succeeded', finished_at__lt=now-timedelta(hours=1)) |
        Q(status__in=('failed', 'partial'), finished_at__lt=now-timedelta(hours=24)),
        pages_purged_at__isnull=True,
    )


def inspect_history(*, round_deadline=None):
    """Inspect small metadata tables, not historical JSON or full row digests."""
    deadline = BatchDeadline(round_deadline if round_deadline is not None else monotonic()+2)
    with transaction.atomic():
        deadline.arm()
        stock = stock_retention.cleanup_candidates().aggregate(count=Count('pk'), oldest=Min('created_at'))
        deadline.arm()
        runs = terminal_candidates().aggregate(count=Count('pk'), oldest=Min('finished_at'))
    return {
        'stockSnapshots': stock['count'], 'syncRuns': runs['count'],
        'oldestStockAt': stock['oldest'].isoformat() if stock['oldest'] else None,
        'oldestSyncFinishedAt': runs['oldest'].isoformat() if runs['oldest'] else None,
    }


def cleanup_pages_batch(round_deadline, *, batch_size=100):
    deadline = BatchDeadline(round_deadline)
    with transaction.atomic():
        deadline.arm()
        query = terminal_candidates().order_by('finished_at', 'id')
        if connection.features.has_select_for_update_skip_locked:
            query = query.select_for_update(skip_locked=True)
        else:
            query = query.select_for_update()
        row = query.values('pk', 'pages_purge_started_at').first()
        if row is None:
            return {'state': 'empty_or_locked'}
        now = timezone.now()
        # Retry takes the same run lock. The marker commits with the first batch.
        if row['pages_purge_started_at'] is None:
            deadline.arm()
            WarehouseSyncRun.objects.filter(pk=row['pk']).update(pages_purge_started_at=now)
        deadline.arm()
        ids = list(WarehouseSyncPage.objects.filter(run_id=row['pk']).order_by('id').values_list('id', flat=True)[:batch_size])
        deleted = 0
        if ids:
            deadline.arm()
            deleted = WarehouseSyncPage.objects.filter(pk__in=ids)._raw_delete(connection.alias)
        finished = int(len(ids) < batch_size)
        if finished:
            deadline.arm()
            WarehouseSyncRun.objects.filter(pk=row['pk']).update(pages_purged_at=now)
        result = {'state': 'progress', 'syncPages': deleted, 'syncRunsCompleted': finished}
    return result


def cleanup_history(*, budget=DEFAULT_BUDGET_SECONDS, stock_batch_size=1000, page_batch_size=100,
                    resources=('stock', 'pages')):
    global _stalled_rounds
    if not math.isfinite(budget) or not 0 < budget <= 60:
        raise ValueError('清理预算必须大于0且不超过60秒')
    if not 1 <= stock_batch_size <= 1000 or not 1 <= page_batch_size <= 100:
        raise ValueError('库存批次上限1000，分页批次上限100')
    if not resources or set(resources) - {'stock', 'pages'}:
        raise ValueError('清理资源无效')
    if connection.in_atomic_block:
        raise ValueError('历史清理必须在独立连接事务之外启动')
    started = monotonic()
    result = {'applied': True, 'deleted': dict.fromkeys(
        ('stockRows', 'stockPositions', 'stockSnapshots', 'syncPages', 'syncRunsCompleted'), 0),
        'batches': 0, 'timeouts': 0, 'errors': [], 'skips': {}, 'candidates': None}
    # Explicit deployment configuration survives process/container/DB restarts.
    # Missing/invalid values fail closed; tests opt in to isolated deletion.
    if os.getenv('PROCUREMENT_HISTORY_CLEANUP_PAUSED', '1').strip() != '0':
        result['skips']['cleanup_paused'] = 1
        result['elapsedMs'] = round((monotonic()-started)*1000, 2)
        return result
    acquired = False
    process_acquired = _process_lock.acquire(blocking=False)
    try:
        if not process_acquired:
            result['skips']['cleanup_busy'] = 1
            return result
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_try_advisory_lock(%s)', [CLEANUP_LOCK_ID])
                acquired = cursor.fetchone()[0]
            if not acquired:
                result['skips']['cleanup_busy'] = 1
                return result
        pending = list(resources)
        end = started + budget
        # Leave a small part of the same round budget for the metadata summary.
        work_end = end - min(2.0, budget / 10)
        while pending and monotonic() < work_end:
            for resource in list(pending):
                if monotonic() >= work_end:
                    break
                try:
                    batch = (stock_retention.cleanup_batch(work_end, batch_size=stock_batch_size)
                             if resource == 'stock' else cleanup_pages_batch(work_end, batch_size=page_batch_size))
                except (DatabaseError, MaintenanceDeadlineExceeded) as exc:
                    code = database_error_code(exc)
                    if isinstance(exc, MaintenanceDeadlineExceeded) or code in ('57014', '55P03'):
                        result['timeouts'] += 1
                    result['errors'].append({'resource': resource, 'type': type(exc).__name__, 'sqlstate': code})
                    logger.exception('warehouse_history_cleanup_batch_failed resource=%s sqlstate=%s', resource, code)
                    pending.remove(resource)
                    continue
                if batch['state'] != 'progress':
                    reason = resource + '_' + batch['state']
                    result['skips'][reason] = result['skips'].get(reason, 0) + 1
                    pending.remove(resource)
                else:
                    result['batches'] += 1
                    for key in result['deleted']:
                        result['deleted'][key] += batch.get(key, 0)
        if pending:
            result['skips']['time_budget'] = 1
        try:
            result['candidates'] = inspect_history(round_deadline=end)
        except (DatabaseError, MaintenanceDeadlineExceeded) as exc:
            code = database_error_code(exc)
            if isinstance(exc, MaintenanceDeadlineExceeded) or code in ('57014', '55P03'):
                result['timeouts'] += 1
            result['errors'].append({'resource': 'inspection', 'type': type(exc).__name__, 'sqlstate': code})
            logger.exception('warehouse_history_cleanup_inspection_failed')
        if set(resources) == {'stock', 'pages'}:
            candidates = result['candidates']
            remaining = candidates and (candidates['stockSnapshots'] or candidates['syncRuns'])
            _stalled_rounds = _stalled_rounds + 1 if remaining and not result['batches'] else 0
            if _stalled_rounds >= 3:
                logger.warning('warehouse_history_cleanup_stalled rounds=%s candidates=%s', _stalled_rounds, candidates)
        return result
    finally:
        try:
            if acquired:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_unlock(%s)', [CLEANUP_LOCK_ID])
        finally:
            if process_acquired:
                _process_lock.release()
            result['elapsedMs'] = round((monotonic()-started)*1000, 2)
            logger.info('warehouse_history_cleanup result=%s', result)
