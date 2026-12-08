from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from ...application.errors import DomainError
from ..categories.numbering import lock_catalog
from .models import CatalogSyncState
from .client import ProductArchiveClient, timestamp, validate_page, source_error
from .writer import apply_rows


@transaction.atomic
def acquire(full):
    lock_catalog()
    state = CatalogSyncState.objects.select_for_update().filter(source='product-archive').first()
    if not state or not state.activated_at:
        raise DomainError('尚未执行产品档案主档切换，自动同步未启动',code='CATALOG_NOT_ACTIVATED',status_code=409)
    now = timezone.now()
    if state.lease_until and state.lease_until > now:
        return None
    if state.mode and state.window_until and now-state.window_until >= timedelta(hours=23):
        state.mode = ''  # signed upstream cursors expire after one day; safely replay from checkpoint
    if not state.mode:
        state.mode = 'full' if full or not state.last_full_at or now-state.last_full_at >= timedelta(days=1) else 'incremental'
        state.window_since = state.checkpoint-timedelta(minutes=5) if state.mode == 'incremental' and state.checkpoint else None
        state.window_until, state.cursor, state.counts = None,'',{}
        state.page_revision,state.page_source_id,state.catalog_version,state.processed_count = None,None,'',0
    state.lease_owner, state.lease_until = uuid4().hex,now+timedelta(seconds=120)
    state.save()
    return state


def run_sync(*, full=False, client=None, heartbeat=lambda:None):
    state = acquire(full)
    if state is None:
        return {'status':'busy'}
    owner = state.lease_owner
    client = client or ProductArchiveClient()
    cursors = set()
    try:
        while True:
            heartbeat()
            params = {'limit':500,'cursor':state.cursor or None,
                      'updatedSince':state.window_since.isoformat() if state.window_since else None,
                      'syncUntil':state.window_until.isoformat() if state.window_until else None}
            page = validate_page(client.page(**params),params)
            if state.mode == 'full':
                if not isinstance(page.get('catalogVersion'),str) or not isinstance(page.get('catalogCount'),int):
                    raise source_error('来源缺少完整目录校验信息')
                if state.catalog_version and state.catalog_version != page['catalogVersion']:
                    raise DomainError('来源目录变化，将重读全量',code='CATALOG_WINDOW_EXPIRED',status_code=409)
                if not page['nextCursor'] and state.processed_count+len(page['items']) != page['catalogCount']:
                    raise source_error('来源全量目录数量不完整')
            if state.page_revision and page['items'] and (timestamp(page['items'][0]['updatedAt']),int(page['items'][0]['id'])) <= (state.page_revision,state.page_source_id):
                raise source_error('产品档案物料跨页顺序无效')
            if page['nextCursor'] and page['nextCursor'] in cursors:
                raise source_error('产品档案物料同步游标重复')
            cursors.add(page['nextCursor'])
            with transaction.atomic():
                lock_catalog()
                state = CatalogSyncState.objects.select_for_update().get(source='product-archive')
                if state.lease_owner != owner:
                    return {'status':'lease_lost'}
                counts = apply_rows(page['items'])
                if page['items']:
                    state.page_revision,state.page_source_id = timestamp(page['items'][-1]['updatedAt']),int(page['items'][-1]['id'])
                state.catalog_version = page.get('catalogVersion','')
                state.processed_count += len(page['items'])
                state.counts = {key:state.counts.get(key,0)+value for key,value in counts.items()}
                state.window_until,state.cursor = timestamp(page['syncUntil']),page['nextCursor'] or ''
                state.lease_until,state.last_error = timezone.now()+timedelta(seconds=120),''
                if not state.cursor:
                    state.checkpoint,state.last_success_at = state.window_until,timezone.now()
                    if state.mode == 'full':
                        state.last_full_at = state.last_success_at
                    result = {'status':'complete','mode':state.mode,**state.counts}
                    state.mode,state.lease_owner,state.lease_until = '','',None
                state.save()
            if not state.cursor:
                return result
    except Exception as exc:
        reset = {'mode':'','cursor':'','window_until':None} if getattr(exc,'code','') == 'CATALOG_WINDOW_EXPIRED' else {}
        CatalogSyncState.objects.filter(source='product-archive',lease_owner=owner).update(
            last_error=str(exc)[:1000],lease_owner='',lease_until=None,**reset)
        raise
