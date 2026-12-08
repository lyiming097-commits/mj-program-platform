"""Immutable publication, globally serialized visibility, bounded cursors."""
import copy
import hashlib
import os
import tempfile
from pathlib import Path
from uuid import uuid4
from django.core import signing
from django.db import transaction
from django.db.models import OuterRef, Subquery, Max
from django.utils import timezone
from .models import (ProcurementRelease, ProcurementReleaseClock, ProcurementReleaseCommand,
                     ProcurementReleaseAttachment, ProcurementPreparation, ProcurementProjection, ProcurementReturn)
from .protocol import *
from .preparation import order_for, revision, actor, company, validate_people, payload_from, catalog
from .split_return import confirmed_resolution, current_open_return, has_split_reset


def eligible(order):
    require(not order.deleted_at and not order.archived_at and order.lifecycle not in ('cancelled','completed'),
            '订单已删除、取消或归档','ORDER_CLOSED',409)


def prepare_files(order, selections):
    from ..api.sales_records import _attachment_path, _attachment_root
    from ..domain.sales_records import SalesRecordAttachment
    require(isinstance(selections,list) and len(selections)<=100,'附件最多100项','PAYLOAD_TOO_LARGE',413)
    result=[]
    for selection in selections:
        obj(selection,['attachmentId','purpose','sourceLineIds'])
        ident(selection['attachmentId'],'attachmentId')
        row=SalesRecordAttachment.objects.filter(pk=selection['attachmentId'],order=order,deleted_at__isnull=True).first()
        require(row is not None,'附件不属于当前订单','ATTACHMENT_NOT_FOUND',404)
        path=_attachment_path(row)
        require(path and path.is_file(),'原件不存在','ATTACHMENT_NOT_FOUND',404)
        # Retain immutable content-addressed originals even if current uploads
        # are later removed. No user path or external URL enters the manifest.
        content=path.read_bytes()
        require(0<len(content)<=10*1024*1024,'附件为空或超过容量限制','PAYLOAD_TOO_LARGE',413)
        sha=hashlib.sha256(content).hexdigest()
        key='procurement-releases/'+sha+'/content'
        target=_attachment_root()/key
        target.parent.mkdir(parents=True,exist_ok=True)
        fd,temporary=tempfile.mkstemp(prefix='.pending-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb') as output:
                output.write(content);output.flush();os.fsync(output.fileno())
            try:os.link(temporary,target)
            except FileExistsError:
                require(hashlib.sha256(target.read_bytes()).hexdigest()==sha,'归档原件校验失败','SNAPSHOT_CONFLICT',409)
        finally:Path(temporary).unlink(missing_ok=True)
        result.append((key,{**selection,'filename':Path(row.name.replace('\\','/')).name,
            'contentType':row.content_type,'size':str(len(content)),'sha256':sha}))
    return sorted(result,key=lambda pair:pair[1]['attachmentId'])


def summary(row):
    return {'releaseId':str(row.pk),'sourceOrderId':str(row.order_id),'sourceOrderNumber':row.source_order_number,
            'sourceRevision':str(row.revision),'action':row.action,'contentSignature':row.content_signature,
            'publishedAt':row.published_at.isoformat()}


def publish(request,order_id,command,*,_job_context=None):
    obj(command,['operationId','expectedUpdatedAt','action','reason'],['returnResolution'])
    ident(command['operationId'],'operationId')
    require(command['action'] in ('upsert','withdraw','cancel'),'发布动作无效')
    text(command['reason'],'reason',2000,empty=command['action']=='upsert')
    def resolve(*,lock=False):
        if _job_context is not None:
            from .automatic import resolve_publication_order
            return resolve_publication_order(order_id,_job_context,lock=lock)
        return order_for(request,order_id,write=True,lock=lock)
    order=resolve()
    command_signature=digest(command)
    replay=ProcurementReleaseCommand.objects.filter(order=order,operation_id=command['operationId']).select_related('release').first()
    if replay:
        require(replay.signature==command_signature,'相同操作号对应不同内容','IDEMPOTENCY_CONFLICT',409)
        return replay.release,False
    if _job_context is None: revision(order,command['expectedUpdatedAt'])
    files=[]
    if command['action']=='upsert':
        eligible(order)
        if _job_context is None:
            back = order.procurement_returns.filter(status__in=['open','resubmitted']).order_by('-event__result_version').first()
            require(not back or not has_split_reset(order, back),
                    '请在商务拆单节点填写处理说明并完成确认', 'RETURN_SPLIT_CONFIRMATION_REQUIRED', 409)
        prep=ProcurementPreparation.objects.filter(order=order).first()
        require(prep is not None,'请先保存采购发布资料','PREPARATION_REQUIRED',409)
        prepared=copy.deepcopy(prep.data)
        company(prepared['companySubjectId'])
        validate_people([prepared['requesterUserId'],order.owner_user_id,order.business_user_id])
        ids=','.join(sorted({r['productArchiveId'] for r in prepared['lines'] if r['requiresProcurement']}))
        products={p['productArchiveId']:p for p in catalog({'ids':ids,'pageSize':100})['items']} if ids else {}
        for row in prepared['lines']:
            if row['requiresProcurement']:
                current=products.get(row['productArchiveId'])
                require(current and current['productArchiveRevision']==row['productArchiveRevision'],
                        '产品档案已变化，请重新核对','PRODUCT_CHANGED',409,line=row['sourceLineId'])
        files=prepare_files(order,prepared['attachments'])
        payload=payload_from(order,prepared,[metadata for _,metadata in files])
    else: payload=None
    with transaction.atomic():
        order=resolve(lock=True)
        replay=ProcurementReleaseCommand.objects.filter(order=order,operation_id=command['operationId']).select_related('release').first()
        if replay:
            require(replay.signature==command_signature,'相同操作号对应不同内容','IDEMPOTENCY_CONFLICT',409)
            return replay.release,False
        if _job_context is None: revision(order,command['expectedUpdatedAt'])
        last=order.procurement_releases.order_by('-revision').first()
        resolution=None
        current_return=order.procurement_returns.select_for_update().filter(status__in=['open','resubmitted']).order_by('-event__result_version').first()
        if command['action']=='upsert':
            eligible(order)
            require(ProcurementPreparation.objects.get(order=order).data==prepared,'采购草稿已变化','VERSION_CONFLICT',409)
            payload=payload_from(order,prepared,[metadata for _,metadata in files])
            if current_return:
                incoming=command.get('returnResolution')
                if has_split_reset(order, current_return):
                    effective = current_open_return(order)
                    confirmed = confirmed_resolution(order, effective) if effective and effective.pk == current_return.pk else None
                    require(_job_context is not None and confirmed and incoming == confirmed,
                            '请在商务拆单节点填写处理说明并完成确认', 'RETURN_SPLIT_CONFIRMATION_REQUIRED', 409)
                require(incoming,'采购退回后须明确重新提交','RETURN_RESOLUTION_REQUIRED',409)
                obj(incoming,['returnId','expectedReturnVersion','resolutionNote'])
                require(incoming['returnId']==str(current_return.pk),'退回记录已被更新','RETURN_SUPERSEDED',409)
                require(version(incoming['expectedReturnVersion'],'expectedReturnVersion')==current_return.version,'退回处理记录已变化','RETURN_VERSION_CONFLICT',409)
                text(incoming['resolutionNote'],'resolutionNote',2000)
                resolution={'returnId':str(current_return.pk),'returnEventId':str(current_return.event_id),
                    'returnedReleaseId':str(current_return.event.release_id),'returnedSourceRevision':str(current_return.event.release.revision),
                    'resolutionNote':incoming['resolutionNote'].strip()}
            else: require(not command.get('returnResolution'),'退回已解决或被替代','RETURN_SUPERSEDED',409)
        else:
            require(last is not None,'尚未发布采购需求','SOURCE_NOT_FOUND',404)
            require(command['action']!='cancel' or order.lifecycle=='cancelled','订单取消尚未生效','ORDER_NOT_CANCELLED',409)
            payload={'companySubjectId':last.company_subject_id,'reason':command['reason'].strip(),'effectiveAt':timezone.now().isoformat()}
        # Repeated upsert of identical business content reuses the original.
        business={'action':command['action'],'payload':payload}
        if resolution: business['returnResolution']=resolution
        business_sig=digest(business)
        if command['action']=='upsert' and last and not resolution and last.business_signature!=business_sig:
            from .guards import protected
            require(not protected(order.pk),'采购需求已发布，请先取得正式撤回回执或按退回要求重新提交','PROCUREMENT_FORMAL_CHANGE_REQUIRED',409)
        if last and last.business_signature==business_sig and not resolution:
            row=last; created=False
        else:
            # A single row serializes sequence allocation through COMMIT, so a
            # reader can never checkpoint beyond an uncommitted lower event.
            ProcurementReleaseClock.objects.get_or_create(key='v1')
            clock=ProcurementReleaseClock.objects.select_for_update().get(pk='v1')
            require(clock.sequence<MAX_VERSION and (not last or last.revision<MAX_VERSION),'发布版本已达上限','VERSION_EXHAUSTED',409)
            clock.sequence+=1; clock.save(update_fields=['sequence'])
            release_id=uuid4(); published=timezone.now()
            snapshot={'contractVersion':VERSION,'releaseId':str(release_id),'sourceApp':'production-order-new',
                'sourceOrderId':str(order.pk),'sourceOrderNumber':order.business_no,'sourceRevision':str(last.revision+1 if last else 1),
                'sourceUpdatedAt':order.updated_at.isoformat(),'action':command['action'],'publishedAt':published.isoformat(),
                'publishedBy':actor(request),'payload':payload}
            if resolution: snapshot['returnResolution']=resolution
            snapshot['contentSignature']=signature(snapshot)
            validate_release(snapshot)
            row=ProcurementRelease.objects.create(id=release_id,order=order,revision=int(snapshot['sourceRevision']),sequence=clock.sequence,
                action=command['action'],company_subject_id=payload['companySubjectId'],source_order_number=order.business_no,
                business_signature=business_sig,content_signature=snapshot['contentSignature'],snapshot=snapshot,
                canonical_content=canonical(snapshot).decode(),published_at=published)
            ProcurementReleaseAttachment.objects.bulk_create([ProcurementReleaseAttachment(release=row,attachment_id=m['attachmentId'],storage_key=k,metadata=m) for k,m in files])
            if resolution:
                current_return.status='resubmitted'; current_return.version+=1; current_return.latest_resubmission=row
                current_return.history=[*current_return.history,{'action':'resubmitted','releaseId':str(row.pk),'sourceRevision':str(row.revision),
                    'resolutionNote':resolution['resolutionNote'],'operator':actor(request),'at':published.isoformat()}]
                current_return.save()
            ProcurementProjection.objects.get_or_create(order=order)
            created=True
        ProcurementReleaseCommand.objects.create(order=order,operation_id=command['operationId'],signature=command_signature,release=row,operator=actor(request))
        if _job_context is None:
            from .models import ProcurementPublicationJob
            from .automatic import ACTIVE
            ProcurementPublicationJob.objects.filter(order=order,status__in=ACTIVE).update(
                status='published' if command['action']=='upsert' else 'cancelled',release=row,issues=[],last_error='',
                lease_token=None,lease_until=None,updated_at=timezone.now())
    return row,created


def page(request,kind,caller):
    allowed={'pageSize','cursor','companySubjectId','q'} if kind=='releases' else {'pageSize','cursor','afterSequence'}
    require(set(request.GET)<=allowed and all(len(request.GET.getlist(k))==1 for k in request.GET),'分页参数无效')
    try: size=int(request.GET.get('pageSize','20'))
    except ValueError: raise BridgeError('分页大小无效')
    require(size in (20,50,100),'分页大小须为20、50或100')
    filters={k:request.GET.get(k,'') for k in ('companySubjectId','q')} if kind=='releases' else {}
    cursor=request.GET.get('cursor')
    if cursor:
        require(not request.GET.get('afterSequence'),'续页不能同时指定增量序号')
        try: state=signing.loads(cursor,salt='procurement-release-v1',max_age=86400)
        except signing.SignatureExpired: raise BridgeError('游标已过期，请从持久化边界恢复','CURSOR_EXPIRED',410)
        except signing.BadSignature: raise BridgeError('游标无效')
        require(state['caller']==caller and state['kind']==kind and state['filters']==filters and state['size']==size,'游标与查询不匹配')
    else:
        upper=ProcurementRelease.objects.aggregate(value=Max('sequence'))['value'] or 0
        state={'caller':caller,'kind':kind,'filters':filters,'size':size,'upper':upper,'after':
               version(request.GET.get('afterSequence','0'),'afterSequence',zero=True) if kind=='changes' else '', 'asOf':timezone.now().isoformat()}
    base=ProcurementRelease.objects.filter(sequence__lte=state['upper'])
    if kind=='releases':
        latest=ProcurementRelease.objects.filter(order_id=OuterRef('order_id'),sequence__lte=state['upper']).order_by('-sequence').values('pk')[:1]
        base=base.filter(pk=Subquery(latest))
        if filters['companySubjectId']: base=base.filter(company_subject_id=filters['companySubjectId'])
        if filters['q']: base=base.filter(source_order_number__icontains=filters['q'])
        if state['after']: base=base.filter(order_id__gt=state['after'])
        rows=list(base.order_by('order_id')[:size+1])
    else: rows=list(base.filter(sequence__gt=state['after']).order_by('sequence')[:size+1])
    more=len(rows)>size; rows=rows[:size]
    if rows: state['after']=str(rows[-1].order_id) if kind=='releases' else rows[-1].sequence
    next_cursor=signing.dumps(state,salt='procurement-release-v1',compress=True) if more else None
    if kind=='releases': return {'ok':True,'items':[summary(r) for r in rows],'pageSize':size,'snapshotSequence':str(state['upper']),
        'nextCursor':next_cursor,'hasMore':more,'asOf':state['asOf']}
    return {'ok':True,'items':[{'sequence':str(r.sequence),'eventId':str(r.event_id),**summary(r),'occurredAt':r.published_at.isoformat()} for r in rows],
        'upperSequence':str(state['upper']),'nextAfterSequence':str(state['after'] if more else max(state['upper'],state['after'])),
        'nextCursor':next_cursor,'hasMore':more}
