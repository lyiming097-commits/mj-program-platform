"""Independent durable inbox/outbox worker; never runs from a business GET."""
import hashlib
from datetime import timedelta
from pathlib import Path
from urllib import request
from urllib.parse import urlencode, quote
from uuid import uuid4
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import CommerceSyncState, CommerceInbox, CommerceDelivery, CommerceSource
from .protocol import BridgeError, require, validate_release, FEATURES, VERSION, version
from .transport import call, credentials, base_url
from .intake import apply_release, intake_block_reason
from .events import receipt
from .refresh import complete_refresh

LEASE_SECONDS=300


def lease(model,pk,statuses):
    with transaction.atomic():
        row=model.objects.select_for_update().get(pk=pk)
        now=timezone.now()
        if row.status not in statuses or row.next_attempt_at>now or (row.lease_until and row.lease_until>now):
            return None
        row.lease_token=uuid4();row.lease_until=timezone.now()+timedelta(seconds=LEASE_SECONDS);row.save()
        return row


def failure(row,exc):
    attempts=getattr(row,'attempts',0)+1
    delay=[5,15,60,300][min(attempts-1,3)]
    values={'lease_until':None,'lease_token':None,'next_attempt_at':timezone.now()+timedelta(seconds=delay)}
    message=str(exc)[:1000]
    if isinstance(row,CommerceInbox):
        values.update(status='blocked',attempts=attempts,error={'code':getattr(exc,'code','SOURCE_UNAVAILABLE'),'message':message})
    elif isinstance(row,CommerceDelivery):values.update(attempts=attempts,error=message)
    else:values['last_error']=message
    type(row).objects.filter(pk=row.pk,lease_token=row.lease_token).update(**values)


def capabilities():
    result=call('capabilities')
    require(result.get('contractVersion')==VERSION and all(result.get('features',{}).get(key) is True for key in FEATURES),
            '商务接口能力不完整，尚未接通','CAPABILITY_REQUIRED',503)


@transaction.atomic
def claim_page():
    state,_=CommerceSyncState.objects.select_for_update().get_or_create(key='v1')
    now=timezone.now()
    if state.manual_apply_through is not None or (state.lease_until and state.lease_until>now):
        return None
    manual=state.manual_requested_generation>state.manual_completed_generation
    if state.next_attempt_at>now and (not manual or state.last_error):
        return None
    if manual and not state.manual_active_generation:
        state.manual_active_generation=state.manual_completed_generation+1
        state.manual_needs_fresh_page=bool(state.cursor)
    state.lease_token=uuid4()
    state.lease_until=now+timedelta(seconds=LEASE_SECONDS)
    state.save(update_fields=['manual_active_generation','manual_needs_fresh_page','lease_token','lease_until'])
    return state


def ingest_page():
    if intake_block_reason():
        return
    state=claim_page()
    if state is None:return
    try:
        capabilities()
        kind='changes' if state.initialized else 'releases'
        params={'pageSize':100}
        if state.cursor:params['cursor']=state.cursor
        elif state.initialized:params['afterSequence']=str(state.checkpoint)
        payload=call(kind+'?'+urlencode(params))
        require(isinstance(payload.get('items'),list) and type(payload.get('hasMore')) is bool,'同步分页格式无效')
        boundary=version(payload['upperSequence' if state.initialized else 'snapshotSequence'],'sequence',zero=True)
        require(not state.initialized or boundary>=state.checkpoint,'增量边界不能回退','SNAPSHOT_CONFLICT',409)
        next_cursor=payload.get('nextCursor')
        require(not payload['hasMore'] or isinstance(next_cursor,str) and next_cursor and next_cursor!=state.cursor,'同步游标未推进')
        with transaction.atomic():
            current=CommerceSyncState.objects.select_for_update().get(pk=state.pk)
            if current.lease_token!=state.lease_token:return
            if intake_block_reason():
                current.lease_token = current.lease_until = None
                current.save(update_fields=['lease_token', 'lease_until'])
                return
            if state.cursor:require(boundary==current.snapshot_sequence,'同步边界变化','SNAPSHOT_CONFLICT',409)
            for item in payload['items']:
                rev=version(item['sourceRevision'])
                event_sequence=version(item['sequence'],'sequence') if state.initialized else None
                require(event_sequence is None or state.checkpoint<event_sequence<=boundary,'增量序号超出边界')
                existing=CommerceInbox.objects.filter(source_order_id=item['sourceOrderId'],revision=rev).first()
                if existing:require(str(existing.release_id)==item['releaseId'],'同来源版本出现不同发布','SNAPSHOT_CONFLICT',409)
                else:CommerceInbox.objects.create(release_id=item['releaseId'],source_order_id=item['sourceOrderId'],revision=rev,
                        event_id=item.get('eventId'),sequence=event_sequence,summary=item)
            current.snapshot_sequence=boundary
            current.cursor=next_cursor if payload['hasMore'] else ''
            if not current.cursor:
                now=timezone.now()
                current.checkpoint=boundary;current.initialized=True;current.last_success_at=now
                current.next_attempt_at=now+timedelta(seconds=60)
                if current.manual_active_generation:
                    if current.manual_needs_fresh_page:
                        current.manual_needs_fresh_page=False
                    else:
                        current.manual_apply_through=now
            current.last_error='';current.lease_token=None;current.lease_until=None;current.save()
    except BridgeError as exc:
        if exc.code in ('CURSOR_EXPIRED','RESYNC_REQUIRED'):
            CommerceSyncState.objects.filter(pk=state.pk,lease_token=state.lease_token).update(
                cursor='',manual_needs_fresh_page=False,lease_token=None,lease_until=None,
                last_error=str(exc),next_attempt_at=timezone.now(),
            )
        else:failure(state,exc)
    except Exception as exc:failure(state,exc)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise BridgeError('原件下载不允许跳转','ATTACHMENT_INVALID',409)


def archive_files(inbox,release):
    if release['action']!='upsert':return []
    result=[]
    maximum=settings.PROCUREMENT_ATTACHMENT_MAX_BYTES
    for metadata in release['payload']['attachments']:
        require(int(metadata['size'])<=maximum,'原件超过采购容量限制','PAYLOAD_TOO_LARGE',413)
        key='commerce/'+str(inbox.release_id)+'/'+hashlib.sha256(metadata['attachmentId'].encode()).hexdigest()+'/content'
        path=Path(settings.MEDIA_ROOT)/key
        if path.is_file():
            with path.open('rb') as saved: checksum=hashlib.file_digest(saved,'sha256').hexdigest()
            require(path.stat().st_size==int(metadata['size']) and checksum==metadata['sha256'],'已归档原件摘要不一致','SNAPSHOT_CONFLICT',409)
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            temporary=path.with_name('pending-'+str(inbox.lease_token))
            try:
                url=base_url()+'/releases/'+release['releaseId']+'/attachments/'+quote(metadata['attachmentId'],safe='')+'/content'
                req=request.Request(url,headers=credentials())
                total=0;sha=hashlib.sha256();header=b''
                with request.build_opener(NoRedirect()).open(req,timeout=30) as response, temporary.open('xb') as output:
                    response_type=response.headers.get('Content-Type','').split(';')[0].lower()
                    require(response_type==metadata['contentType'].split(';')[0].lower(),'原件类型与清单不一致','ATTACHMENT_INVALID',409)
                    while True:
                        chunk=response.read(65536)
                        if not chunk:break
                        if not header:header=chunk[:16]
                        total+=len(chunk);require(total<=maximum and total<=int(metadata['size']),'原件超过容量限制','PAYLOAD_TOO_LARGE',413)
                        sha.update(chunk);output.write(chunk)
                require(total==int(metadata['size']) and sha.hexdigest()==metadata['sha256'],'原件长度或摘要不一致','SNAPSHOT_CONFLICT',409)
                signatures={'application/pdf':b'%PDF-','image/png':b'\x89PNG\r\n\x1a\n','image/jpeg':b'\xff\xd8\xff'}
                if response_type in signatures:require(header.startswith(signatures[response_type]),'原件实际类型不符','ATTACHMENT_INVALID',409)
                require(CommerceInbox.objects.filter(pk=inbox.pk,lease_token=inbox.lease_token).exists(),'原件下载租约已被接管','LEASE_LOST',409)
                temporary.replace(path)
            finally:temporary.unlink(missing_ok=True)
        result.append({**metadata,'storageKey':key})
    return result


def consume(limit=20):
    if intake_block_reason():
        return
    ids=list(CommerceInbox.objects.filter(status__in=['pending','blocked'],next_attempt_at__lte=timezone.now()).filter(
        Q(lease_until__isnull=True)|Q(lease_until__lte=timezone.now())).order_by('source_order_id','revision').values_list('pk',flat=True)[:limit])
    for ident in ids:
        inbox=lease(CommerceInbox,ident,('pending','blocked'))
        if inbox is None:continue
        try:
            release=inbox.snapshot or call('releases/'+str(ident))['item']
            validate_release(release)
            require(release['releaseId']==str(inbox.release_id) and release['sourceOrderId']==str(inbox.source_order_id) and int(release['sourceRevision'])==inbox.revision,'发布与事件身份不一致','SNAPSHOT_CONFLICT',409)
            CommerceInbox.objects.filter(pk=inbox.pk,lease_token=inbox.lease_token).update(snapshot=release)
            inbox.snapshot=release
            files=archive_files(inbox,release)
            with transaction.atomic():
                current=CommerceInbox.objects.select_for_update().get(pk=ident)
                if current.lease_token!=inbox.lease_token:continue
                if intake_block_reason():
                    current.lease_token = current.lease_until = None
                    current.save(update_fields=['lease_token', 'lease_until'])
                    return
                current.snapshot=release;current.attachments=files;current.save()
                delivery=apply_release(release,files)
                current.status='change_required' if delivery.payload['status']=='change_required' else 'applied'
                current.lease_token=None;current.lease_until=None;current.save()
        except Exception as exc:
            # A blocked intake is a durable technical result, not a business
            # rejection. Failed application transaction left no partial task.
            with transaction.atomic():
                current=CommerceInbox.objects.select_for_update().get(pk=ident)
                if current.lease_token!=inbox.lease_token:continue
                failure(current,exc)
                if inbox.snapshot:
                    if not isinstance(exc,BridgeError):
                        exc=BridgeError('采购接入处理失败，请重试或联系管理员','SOURCE_UNAVAILABLE',503,retryable=True)
                    source,_=CommerceSource.objects.get_or_create(source_order_id=inbox.source_order_id)
                    source=CommerceSource.objects.select_for_update(of=('self',)).select_related('task').get(pk=source.pk)
                    receipt(source,inbox.snapshot,'blocked',[{'code':exc.code,'field':exc.detail['field'],'sourceLineId':exc.detail['sourceLineId'],'message':str(exc),'retryable':exc.detail['retryable']}])


def send_pending(limit=50):
    ids=list(CommerceDelivery.objects.filter(status='pending',next_attempt_at__lte=timezone.now()).filter(
        Q(lease_until__isnull=True)|Q(lease_until__lte=timezone.now())).order_by('created_at','id').values_list('pk',flat=True)[:limit])
    for ident in ids:
        row=lease(CommerceDelivery,ident,('pending',))
        if row is None:continue
        try:
            result=call('receipts' if row.kind=='receipt' else 'intake-events',row.payload)['item']
            require(result.get('accepted') is True,'商务未确认接收事件','SOURCE_UNAVAILABLE',503)
            CommerceDelivery.objects.filter(pk=row.pk,lease_token=row.lease_token).update(status='sent',delivered_at=timezone.now(),lease_token=None,lease_until=None,error='')
        except Exception as exc:failure(row,exc)


def tick():
    ingest_page()
    consume()
    complete_refresh()
    send_pending()
    from .progress import refresh_all
    refresh_all()
