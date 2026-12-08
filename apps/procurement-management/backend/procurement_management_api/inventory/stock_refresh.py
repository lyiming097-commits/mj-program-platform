"""Durable, leased, all-company refresh; never executed by a list GET."""
import logging
from time import monotonic
import uuid
from datetime import timedelta
from django.db import transaction, connection
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from ..shared.errors import require
from ..shared.services import signature
from ..warehouse_sync.summary_reader import read_summary
from ..warehouse_sync.live_inventory import apply_inventory_read, ACTOR
from ..warehouse_sync.inventory_preparation import prepare_inventory_read
from .stock_models import (WarehouseStockState, WarehouseStockRefresh, WarehouseStockSnapshot,
                           WarehouseStockRow, WarehouseStockPosition)

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300


def request_refresh(*, ctx=None, scheduled=False):
    with transaction.atomic():
        WarehouseStockState.objects.get_or_create(pk=1)
        state = WarehouseStockState.objects.select_for_update().get(pk=1)
        active = WarehouseStockRefresh.objects.filter(status__in=['queued', 'running']).first()
        if active:
            return active
        now = timezone.now()
        if scheduled and state.next_refresh_at and state.next_refresh_at > now:
            return None
        job = WarehouseStockRefresh.objects.create(trigger='scheduled' if scheduled else 'manual',
            created_by_user_id=ctx.user_id if ctx else ACTOR,
            actor_user_id=getattr(ctx, 'actor_user_id', '') if ctx else '',
            is_proxy=bool(getattr(ctx, 'is_proxy', False)))
        state.next_refresh_at = now + timedelta(seconds=60)
        state.save(update_fields=['next_refresh_at'])
        return job


def publish(read, *, job=None, token=None):
    """One transaction publishes both the old business cache and immutable display data."""
    require(read.get('full'), '只允许发布完整全公司库存', code='WAREHOUSE_INVENTORY_INCOMPLETE', status=409)
    started=monotonic();metrics=dict(read.get('timings') or {});metrics.update(reused=0,rowsWritten=0,positionsWritten=0)
    prepared = prepare_inventory_read(read)
    with transaction.atomic():
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET LOCAL jit=off')
        # All business writers acquire item locks before fact locks. Keep that order.
        phase=monotonic()
        facts = apply_inventory_read(read, prepared=prepared)
        metrics['factsMs']=round((monotonic()-phase)*1000,2)
        # Same mutex as retention: a root cannot disappear while a new reference publishes.
        from .stock_retention import publication_lock
        publication_lock()
        WarehouseStockState.objects.get_or_create(pk=1)
        state = WarehouseStockState.objects.select_for_update().get(pk=1)
        if job:
            current = WarehouseStockRefresh.objects.select_for_update().get(pk=job.pk)
            require(current.status == 'running' and current.lease_token == token and current.lease_until > timezone.now(),
                    '库存刷新租约已失效', code='STOCK_LEASE_LOST', status=409)
        observed = parse_datetime(read['checkedAt'])
        if state.snapshot_id:
            require(state.snapshot.as_of <= observed, '已有更新完整库存，请重新读取', code='WAREHOUSE_STOCK_CHANGED', status=409)
        phase=monotonic()
        lookup = {(f.material_external_id, f.company_external_id, f.warehouse_external_id): f for f in facts}
        from .stock_content import display_digest, reuse_enabled
        digest=display_digest(read,lookup)
        metrics['digestMs']=round((monotonic()-phase)*1000,2)
        previous=state.snapshot if state.snapshot_id else None
        owner=(previous.content_owner_id or previous.pk) if previous and previous.display_digest==digest and reuse_enabled() else None
        snap = WarehouseStockSnapshot.objects.create(as_of=observed,
            scope_signature=read['scopeSignature'], content_signature=read.get('contentSignature') or signature(read['rows']),
            source_snapshot_id=read.get('sourceSnapshotId', ''), companies=read['companies'],
            material_count=len(read['rows']), created_by_user_id=ACTOR,content_owner_id=owner,display_digest=digest)
        phase=monotonic()
        if owner:
            metrics.update(reused=1,buildMs=0,writeMs=0)
        else:
            rows, positions = [], []
            for raw in read['rows']:
                row = WarehouseStockRow(snapshot=snap, material_id=raw['materialId'], code=raw['code'], name=raw['name'],
                    model=raw.get('model', ''), unit=raw['unit'], status=raw['status'], safety=raw['safetyQuantity'],
                    qualified=raw['qualifiedOnHand'], occupied=raw['reservedQuantity'], pending=raw['pendingInspectionQuantity'],
                    allocatable=raw['allocatableQuantity'], payload={k: v for k, v in raw.items() if k != 'positions'}, created_by_user_id=ACTOR)
                rows.append(row)
                for raw_position in raw['positions']:
                    fact = lookup[(raw['materialId'], raw_position['companyId'], raw_position['warehouseId'])]
                    positions.append(WarehouseStockPosition(row=row, fact=fact, company_id=raw_position['companyId'],
                        qualified=raw_position['qualifiedOnHand'], occupied=raw_position['reservedQuantity'],
                        pending=raw_position['pendingInspectionQuantity'], allocatable=raw_position['allocatableQuantity'],
                        payload=raw_position, created_by_user_id=ACTOR))
            metrics['buildMs']=round((monotonic()-phase)*1000,2)
            phase=monotonic()
            WarehouseStockRow.objects.bulk_create(rows, batch_size=1000)
            WarehouseStockPosition.objects.bulk_create(positions, batch_size=1000)
            metrics.update(rowsWritten=len(rows),positionsWritten=len(positions),writeMs=round((monotonic()-phase)*1000,2))
        state.snapshot = snap
        if not job:
            state.next_refresh_at = timezone.now() + timedelta(seconds=60)
        state.save()
        if job:
            current.status, current.snapshot, current.finished_at = 'completed', snap, timezone.now()
            current.lease_until, current.error = None, ''
            current.save()
        commit_started=monotonic()
    metrics['commitMs']=round((monotonic()-commit_started)*1000,2)
    metrics['publishMs']=round((monotonic()-started)*1000,2)
    logger.info('warehouse_stock_publish snapshot=%s metrics=%s',snap.pk,metrics)
    snap.publish_metrics=metrics
    return snap


def execute(job_id, *, heartbeat=None):
    token = uuid.uuid4().hex
    with transaction.atomic():
        job = WarehouseStockRefresh.objects.select_for_update().get(pk=job_id)
        now = timezone.now()
        if job.status not in ['queued', 'running'] or (job.status == 'running' and job.lease_until and job.lease_until > now):
            return job
        job.status, job.lease_token, job.lease_until = 'running', token, now + timedelta(seconds=LEASE_SECONDS)
        job.started_at, job.attempts = now, job.attempts + 1
        job.save()
    try:
        # Cursor pages belong to a single source snapshot. A retry always starts at
        # page one; no partial snapshot survives a crash or an expired cursor.
        def renew():
            updated = WarehouseStockRefresh.objects.filter(pk=job_id,status='running',lease_token=token,
                lease_until__gt=timezone.now()).update(lease_until=timezone.now()+timedelta(seconds=LEASE_SECONDS))
            require(updated, '库存刷新租约已失效',code='STOCK_LEASE_LOST',status=409)
            if heartbeat:
                heartbeat()
        for attempt in range(2):
            try:
                read = read_summary(heartbeat=renew)
                break
            except Exception as exc:
                if attempt or getattr(exc,'code','') not in ['SNAPSHOT_EXPIRED','INVALID_CURSOR']:
                    raise
        renew()
        publish(read, job=job, token=token)
    except Exception as exc:
        logger.exception('全公司库存刷新失败')
        WarehouseStockRefresh.objects.filter(pk=job_id, status='running', lease_token=token).update(
            status='failed', error=str(exc)[:2000], finished_at=timezone.now(), lease_until=None)
    return WarehouseStockRefresh.objects.get(pk=job_id)


def tick(*, heartbeat=None):
    job = request_refresh(scheduled=True)
    if job:
        execute(job.pk, heartbeat=heartbeat)
