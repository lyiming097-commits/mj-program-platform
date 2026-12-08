"""Durable staged replication; no remote call holds a business transaction."""
from collections import defaultdict
from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from ..catalogs.models import Item
from ..shared.errors import DomainError, require
from .client import ArchiveClient, timestamp, validate
from .models import ProcessMaterial, ProcessMaterialSyncState as State, ProcessMaterialSyncRun as Run, ProcessMaterialSyncPage as Page

ACTOR = 'service:product-archive'
INTERVAL = timedelta(minutes=10)


def _state():
    State.objects.get_or_create(key='archive')
    return State.objects.select_for_update().get(key='archive')


@transaction.atomic
def enqueue(actor, operation_id=None, mode='incremental'):
    state = _state()
    if operation_id:
        old = Run.objects.filter(pk=operation_id).first()
        if old:
            require(old.mode == mode, '同步操作号已用于其他同步方式', code='IDEMPOTENCY_CONFLICT', status=409)
            return old
    if state.active_run_id:
        state.next_attempt_at = timezone.now()
        state.save(update_fields=['next_attempt_at'])
        return Run.objects.get(pk=state.active_run_id)
    run = Run.objects.create(id=operation_id or uuid4(), mode=mode, created_by_user_id=actor)
    state.active_run = run
    state.next_attempt_at = timezone.now()
    state.save(update_fields=['active_run', 'next_attempt_at'])
    return run


@transaction.atomic
def claim():
    state = _state()
    now = timezone.now()
    if state.lease_until and state.lease_until > now:
        return None
    if state.next_attempt_at and state.next_attempt_at > now:
        return None
    if not state.active_run_id:
        state.active_run = Run.objects.create(mode='incremental', created_by_user_id=ACTOR)
    run = Run.objects.select_for_update().get(pk=state.active_run_id)
    if not run.until:
        run.since = state.watermark if run.mode != 'full' else None
    run.status = 'running'
    run.error = ''
    run.attempts += 1
    run.save()
    token = uuid4()
    state.lease_token, state.lease_until = token, now + timedelta(seconds=90)
    state.save()
    return run, token


def owned(token):
    state = State.objects.select_for_update().get(key='archive')
    require(state.lease_token == token, '同步执行权已转移，本轮停止', code='MATERIAL_SYNC_LEASE_LOST', status=409)
    return state


def _apply(rows, full, actor):
    """Called only after the entire upstream window has been verified."""
    existing = {x.source_id:x for x in ProcessMaterial.objects.select_for_update(of=('self',)).select_related('item')}
    codes = {r['materialCode'] for r in rows if r['supplyType']=='自制' and not r['deleted']}
    items = defaultdict(list)
    for obj in Item.objects.filter(code__in=codes).order_by('id'):
        items[obj.code].append(obj)
    to_create, to_update, pending_items = [], [], []
    seen, counts = set(), {'newCount':0, 'updatedCount':0, 'unchangedCount':0}
    for raw in rows:
        ident = raw['id']; seen.add(ident)
        active = raw['supplyType']=='自制' and not raw['deleted']
        obj = existing.get(ident)
        if not active and obj is None:
            continue
        if obj and obj.source_updated_at > timestamp(raw['updatedAt']):
            continue
        if obj and obj.snapshot == raw:
            counts['unchangedCount'] += 1
            continue
        fresh = obj is None
        obj = obj or ProcessMaterial(source_id=ident, created_by_user_id=actor)
        obj.snapshot, obj.source_updated_at = raw, timestamp(raw['updatedAt'])
        obj.code, obj.name, obj.specification = raw['materialCode'], raw['materialName'], raw['materialSpec']
        obj.source_unit, obj.category, obj.active = raw['unit'], raw['materialCategory'], active
        if not obj.item_id and active:
            candidates = items.get(obj.code, [])
            exact = [i for i in candidates if i.unit == obj.source_unit and obj.source_unit]
            chosen = exact[0] if len(exact)==1 else candidates[0] if not obj.source_unit and len(candidates)==1 else None
            if chosen:
                obj.item = chosen
                obj.local_unit = chosen.unit
            elif obj.source_unit and not candidates:
                new_item = Item(code=obj.code, name=obj.name, model=obj.specification, unit=obj.source_unit,
                                kind='material', default_supply='make', origin='product-archive',
                                external_item_id=str(ident), created_by_user_id=actor)
                pending_items.append(new_item); items[obj.code].append(new_item)
                obj.item, obj.local_unit = new_item, new_item.unit
        obj.needs_review = False; obj.review_reason = ''
        if obj.item_id:
            linked = obj.item
            if linked.code != obj.code or obj.source_unit and linked.unit != obj.source_unit:
                obj.needs_review = True; obj.review_reason = '来源编码或单位与本地工艺不一致，请核对后重新关联'
        elif items.get(obj.code):
            obj.needs_review = True; obj.review_reason = '同编码存在其他单位或多条本地配置，请确认工艺物料'
        obj.updated_at = timezone.now(); obj.updated_by_user_id = actor
        if fresh:
            to_create.append(obj); counts['newCount'] += 1
        else:
            obj.row_version += 1; to_update.append(obj); counts['updatedCount'] += 1
    # A verified full read is also authoritative for hard removals.
    if full:
        for ident, obj in existing.items():
            if ident not in seen and obj.active:
                obj.active = False; obj.row_version += 1; obj.updated_at=timezone.now()
                obj.updated_by_user_id=actor; to_update.append(obj); counts['updatedCount']+=1
    # Serialize catalog identity creation with manual unit confirmation and source ingress.
    Item.objects.bulk_create(pending_items, batch_size=500)
    ProcessMaterial.objects.bulk_create(to_create, batch_size=500)
    if to_update:
        ProcessMaterial.objects.bulk_update(to_update, ['snapshot','source_updated_at','code','name','specification',
            'source_unit','category','active','item','local_unit','needs_review','review_reason',
            'updated_at','updated_by_user_id','row_version'], batch_size=500)
    counts.update(selfMadeCount=ProcessMaterial.objects.filter(active=True).count(),
                  needsUnitCount=ProcessMaterial.objects.filter(active=True,item__isnull=True,source_unit='',needs_review=False).count(),
                  reviewCount=ProcessMaterial.objects.filter(active=True,needs_review=True).count())
    return counts


@transaction.atomic
def finish(run_id, token):
    state = owned(token)
    run = Run.objects.select_for_update().get(pk=run_id)
    rows, ids, previous = [], set(), None
    for page in run.pages.order_by('position').iterator():
        for raw in page.rows:
            order = timestamp(raw['updatedAt']), raw['id']
            require(raw['id'] not in ids and (previous is None or order > previous),
                    '完整物料目录包含重复或倒序记录', code='MATERIAL_FEED_INVALID', status=502)
            rows.append(raw); ids.add(raw['id']); previous=order
    require(run.since is not None or len(rows)==run.catalog_count, '完整物料目录数量不符', code='MATERIAL_FEED_INVALID', status=502)
    # Global catalog lock is always acquired before per-material and Item locks.
    result = _apply(rows, run.since is None, ACTOR)
    run.status='succeeded'; run.error=''; run.completed_at=timezone.now()
    run.result={**result, 'readCount':len(rows)}; run.save()
    state.watermark=run.until; state.last_success_at=run.completed_at
    state.next_attempt_at=run.completed_at+INTERVAL
    state.active_run=None; state.lease_token=None; state.lease_until=None; state.save()
    run.pages.all().delete()
    return run


def tick(client=None, heartbeat=None):
    claimed=claim()
    if not claimed:
        return None
    run,token=claimed; client=client or ArchiveClient()
    try:
        while run.until is None or run.cursor or not run.pages.exists():
            params={'limit':500, 'updatedSince':run.since.isoformat() if run.since else None,
                    'syncUntil':run.until.isoformat() if run.until else None, 'cursor':run.cursor or None}
            try:
                page=validate(client.page(**params), params)
                if run.since is None and run.catalog_version and run.catalog_version != page['catalogVersion']:
                    raise DomainError('完整读取期间目录变化', code='MATERIAL_FEED_RESTART', status=409)
            except DomainError as exc:
                if exc.code != 'MATERIAL_FEED_RESTART' or run.restarts >= 3:
                    raise
                with transaction.atomic():
                    owned(token); run.pages.all().delete()
                    run.cursor='';run.until=None;run.catalog_version='';run.read_count=0;run.restarts+=1;run.save()
                continue
            with transaction.atomic():
                state=owned(token)
                Page.objects.create(run=run,position=run.pages.count(),rows=page['items'])
                run.until=timestamp(page['syncUntil']);run.cursor=page['nextCursor'] or ''
                run.catalog_version=page['catalogVersion'];run.catalog_count=page['catalogCount']
                run.read_count+=len(page['items']);run.save()
                state.lease_until=timezone.now()+timedelta(seconds=90);state.save(update_fields=['lease_until'])
            if heartbeat:
                heartbeat()
        return finish(run.pk, token)
    except Exception as exc:
        with transaction.atomic():
            state=State.objects.select_for_update().get(key='archive')
            if state.lease_token != token:
                return None
            run.refresh_from_db()
            # Only transient transport failures resume the verified staging window.
            retry=isinstance(exc,DomainError) and exc.code=='MATERIAL_FEED_UNAVAILABLE'
            run.status='retry' if retry else 'failed'
            run.error=(str(exc) if isinstance(exc,DomainError) else '同步处理失败，请重试并检查服务日志')[:1000]
            run.save(update_fields=['status','error'])
            state.lease_token=None;state.lease_until=None
            state.next_attempt_at=timezone.now()+timedelta(seconds=60 if retry else 600)
            if not retry:
                state.active_run=None;run.pages.all().delete()
            state.save()
        if not isinstance(exc,DomainError):
            import logging
            logging.getLogger(__name__).exception('物料同步失败；未提交来源目录')
        return run
