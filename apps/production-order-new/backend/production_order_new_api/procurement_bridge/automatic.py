"""Split-confirmation outbox. No network I/O while holding order/job locks.

The operator is the identity of the accepted split/save command, never an
invented administrator. Workers execute that command, not a new browser login.
Every commit fences the lease, effective confirmation and complete input digest.
"""
import copy
import hashlib
import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ..domain.sales_records import SalesOrderRecord
from ..services.order_stage_restart import stage_events, confirmed_stage
from .models import ProcurementPublicationJob as Job, ProcurementPreparation
from .protocol import BridgeError, require, obj, text, business_date, digest
from .preparation import source_rows, actor, revision, order_for, build_preparation, catalog, validate_people
from .split_return import confirmed_resolution, current_open_return, has_split_reset

ACTIVE = ('pending', 'running', 'retry', 'waiting_data', 'waiting_return')


def enabled(order):
    return not (order.deleted_at or order.archived_at or order.lifecycle in ('cancelled', 'completed')) and confirmed_stage(
        order, 'split', stage_events(order)[0].get('split', {}))


def fingerprint(order):
    prep = ProcurementPreparation.objects.filter(order=order).values_list('data', flat=True).first()
    fields = ('project_name', 'customer_name', 'crm_customer_id', 'crm_company_entity_id', 'owner_user_id',
              'business_user_id', 'order_no', 'split_product_lines', 'details', 'split_locked_at')
    content = {key: getattr(order, key) for key in fields}
    attachments=order.stored_attachments.all()
    if prep is not None:
        selected=[a.get('attachmentId') for a in prep.get('attachments',[]) if isinstance(a,dict)]
        attachments=attachments.filter(pk__in=selected)
    content.update(attachments=list(attachments.order_by('id').values('id','storage_key','name','size','sha256','deleted_at')), preparation=prep, split=stage_events(order)[0].get('split'),
                   procurement=stage_events(order)[1].get('procurement'),
                   lines=list(order.lines.order_by('id').values('id', 'crm_product_line_id', 'kingdee_code',
                       'product_name', 'unit', 'quantity', 'customization_type')))
    return 'sha256:' + hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False,
        cls=DjangoJSONEncoder, separators=(',', ':')).encode()).hexdigest()


def confirmation_operator(order):
    event = stage_events(order)[0].get("split", {})
    if event.get("action") == "confirm_stage" and (event.get("after") or {}).get("procurementReturnResolution"):
        back = current_open_return(order)
        if back and confirmed_resolution(order, back):
            user, who = event["effectiveUserId"], event["actorId"]
            return {"userId": user, "actorUserId": who, "isProxy": user != who}
    return None


def enqueue(order, operator=None, *, reason='source', job_id=None):
    """Caller holds the order lock; its transaction includes the split result."""
    latest = Job.objects.filter(order=order).order_by('-generation').first()
    if not enabled(order):
        Job.objects.filter(order=order, status__in=ACTIVE).update(status='cancelled', lease_token=None,
            lease_until=None, updated_at=timezone.now(), last_error='拆单已重启或订单已关闭')
        return None
    operator = confirmation_operator(order) or operator
    if not operator and not latest:
        return None  # History is deliberately enrolled by the frozen backfill tool.
    signature = fingerprint(order)
    if latest and latest.source_signature == signature and latest.status not in ('cancelled','superseded'):
        if operator and latest.status=='pending':
            latest.operator=operator; latest.source_updated_at=order.updated_at; latest.save()
        if reason in ('preparation', 'retry') and latest.status in ('waiting_data', 'retry', 'waiting_return'):
            latest.status = 'pending'; latest.next_attempt_at = timezone.now()
            if operator: latest.operator = operator
            latest.save()
        return latest
    Job.objects.filter(order=order, status__in=ACTIVE).update(status='superseded', lease_token=None,
        lease_until=None, updated_at=timezone.now())
    return Job.objects.create(id=job_id or uuid4(), order=order, generation=latest.generation+1 if latest else 1,
        source_signature=signature, source_updated_at=order.updated_at, operator=operator or latest.operator)


def observe_order(order):
    # All order lifecycle writers, including cancellation and archive endpoints,
    # share this invalidation path. Existing jobs only; GET never enrolls work.
    if not Job.objects.filter(order=order).exists(): return
    with transaction.atomic():
        locked = SalesOrderRecord.objects.select_for_update().get(pk=order.pk)
        enqueue(locked)


def validate_draft(order, data):
    """Permit missing values, reject malformed/stale inputs before saving."""
    obj(data, ['documentDate', 'requesterUserId', 'companySubjectId', 'packagingMethod',
        'warrantyPeriod', 'note', 'lines', 'attachments'])
    limits = {'documentDate':10,'requesterUserId':64,'companySubjectId':128,'packagingMethod':255,'warrantyPeriod':100,'note':10000}
    for key, limit in limits.items(): text(data[key], key, limit, empty=True)
    if data['documentDate']: business_date(data['documentDate'], 'documentDate')
    sources = source_rows(order)
    require(isinstance(data['lines'], list) and len(data['lines']) <= 500, '执行行超过500条')
    require(all(isinstance(row, dict) for row in data['lines']), '执行行须为对象')
    require({row.get('sourceLineId') for row in data['lines']} == {r['sourceLineId'] for r in sources}
            and len(data['lines']) == len(sources), '请逐行维护当前拆单结果', 'VERSION_CONFLICT', 409)
    for row in data['lines']:
        obj(row, ['sourceLineId', 'requiresProcurement'], ['productArchiveId','productArchiveRevision','requestedDueDate',
            'isCustom','customizationContent','materialAttribute','salesType','shippingMethod','labelContent','note','productMatch'])
        require(type(row['requiresProcurement']) is bool, '请明确是否需要采购')
        for key, limit in (('productArchiveId',100),('productArchiveRevision',255),('requestedDueDate',10),
                ('customizationContent',2000),('materialAttribute',255),('salesType',255),('shippingMethod',255),('labelContent',255),('note',2000)):
            if key in row: text(row[key], key, limit, empty=True)
        if row.get('requestedDueDate'): business_date(row['requestedDueDate'], 'requestedDueDate')
        require(row.get('isCustom') is None or type(row['isCustom']) is bool, '定制类型无效')
        match = row.get('productMatch', {})
        obj(match, [], ['explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed'])
        require(all(type(value) is bool for value in match.values()), '产品核对标记无效')
    require(isinstance(data['attachments'],list) and len(data['attachments']) <= 100, '附件最多100项')
    from .protocol import ident
    for file in data['attachments']:
        obj(file,['attachmentId','purpose','sourceLineIds']); ident(file['attachmentId'],'attachmentId')
        require(file['purpose'] in ('sales_task','sales_contract','drawing','supplement'), '附件用途无效')
        require(isinstance(file['sourceLineIds'],list) and set(file['sourceLineIds']) <= {r['sourceLineId'] for r in sources}, '附件执行行无效')
        require(order.stored_attachments.filter(pk=file['attachmentId'],deleted_at__isnull=True).exists(), '附件不属于当前订单','ATTACHMENT_NOT_FOUND',404)
    result = copy.deepcopy(data); result['sourceSignature'] = digest(sources)
    return result


def bootstrap(order):
    """Use official data only; exact matching returns all duplicates at once."""
    sources = source_rows(order)
    require(len(sources) <= 500, '执行行超过500条','PAYLOAD_TOO_LARGE',413)
    saved = ProcurementPreparation.objects.filter(order=order).first()
    old = copy.deepcopy(saved.data) if saved else {}
    previous = {r['sourceLineId']:r for r in old.get('lines', [])}
    result = {key:old.get(key,'') for key in ('packagingMethod','warrantyPeriod','note')}
    result.update(documentDate=old.get('documentDate') or order.created_at.date().isoformat(),
        requesterUserId=old.get('requesterUserId') or order.owner_user_id,
        companySubjectId=old.get('companySubjectId') or order.crm_company_entity_id,
        attachments=old.get('attachments', [{'attachmentId':str(a.pk),'purpose':'supplement','sourceLineIds':[]} for a in order.stored_attachments.filter(deleted_at__isnull=True).order_by('id')[:101]]), lines=[])
    excluded = stage_events(order)[1].get('procurement') == 'not_required'
    codes = sorted({r['itemCode'] for r in sources if r['itemCode'] and not excluded and
        previous.get(r['sourceLineId'],{}).get('requiresProcurement',True) and
        not previous.get(r['sourceLineId'],{}).get('productArchiveId')})
    products = catalog({'codes':json.dumps(codes,ensure_ascii=False),'pageSize':100}) if codes else {'items':[],'exactCodes':True}
    require(products.get('exactCodes') is True, '采购目录精确匹配能力尚未更新，请配套更新采购后端','CATALOG_UPDATE_REQUIRED',503)
    issues=[]
    def missing(message, field, line=None): issues.append({'message':message,'field':field,'sourceLineId':line})
    for key,label in (('companySubjectId','公司主体'),('requesterUserId','申请人')):
        if not result[key]: missing('请补充'+label,key)
    if not order.owner_user_id or not order.business_user_id: missing('请补充订单业务员和负责商务','people')
    for source in sources:
        row = previous.get(source['sourceLineId'], {})
        item = {k:row.get(k,'') for k in ('productArchiveId','productArchiveRevision','customizationContent',
            'materialAttribute','salesType','shippingMethod','labelContent','note')}
        if not row.get('note'): item['note']=source.get('note','')
        item.update(sourceLineId=source['sourceLineId'], requiresProcurement=not excluded and row.get('requiresProcurement',True),
            requestedDueDate=row.get('requestedDueDate') or source.get('requestedDueDate',''),
            isCustom=row.get('isCustom') if type(row.get('isCustom')) is bool else source['isCustom'],
            productMatch={k:row.get('productMatch',{}).get(k,False) for k in ('explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed')})
        if item['requiresProcurement']:
            candidates=[p for p in products['items'] if p['itemCode']==source['itemCode']]
            if not item['productArchiveId'] and len(candidates)==1:
                product=candidates[0]
                if not product['obsolete'] and all(product.get(k,'')==source.get(k,'') for k in ('itemName','model','unit')):
                    item.update(productArchiveId=product['productArchiveId'],productArchiveRevision=product['productArchiveRevision'])
            if not item['productArchiveId']: missing('请人工确认产品档案（编码、名称、规格、单位须唯一一致且有效）','productArchiveId',source['sourceLineId'])
            if not item['requestedDueDate']: missing('请补充要求交期','requestedDueDate',source['sourceLineId'])
            if type(item['isCustom']) is not bool: missing('请确认标准或定制属性','isCustom',source['sourceLineId'])
        result['lines'].append(item)
    result['sourceSignature']=digest(sources)
    return result,issues


def resolve_publication_order(order_id, context, *, lock=False):
    job_id, token = context
    order = (SalesOrderRecord.objects.select_for_update() if lock else SalesOrderRecord.objects).get(pk=order_id)
    job = (Job.objects.select_for_update() if lock else Job.objects).get(pk=job_id,order=order)
    require(job.status=='running' and job.lease_token==token and job.lease_until>timezone.now()
        and enabled(order) and job.source_signature==fingerprint(order), '自动下发任务已过期', 'AUTO_JOB_STALE',409)
    return order


def claim():
    now=timezone.now()
    due=Q(status__in=('pending','retry'),next_attempt_at__lte=now)|Q(status='running',lease_until__lte=now)
    for candidate in Job.objects.filter(due).order_by('next_attempt_at','id').values('id','order_id')[:10]:
        with transaction.atomic():
            order=SalesOrderRecord.objects.select_for_update(skip_locked=True).filter(pk=candidate['order_id']).first()
            if not order: continue
            job=Job.objects.select_for_update().filter(pk=candidate['id']).filter(due).first()
            if not job: continue
            if not enabled(order) or fingerprint(order)!=job.source_signature:
                enqueue(order); continue
            job.status='running'; job.lease_token=uuid4(); job.lease_until=now+timedelta(minutes=5)
            job.attempts+=1; job.save()
            return job
    return None


def finish(job, status, *, issues=None, error='', release=None):
    with transaction.atomic():
        try: order=resolve_publication_order(job.order_id,(job.pk,job.lease_token),lock=True)
        except BridgeError: return
        current=Job.objects.get(pk=job.pk)
        current.status=status; current.issues=issues or []; current.last_error=error[:2000]
        current.release=release; current.lease_token=None; current.lease_until=None
        current.next_attempt_at=timezone.now()+timedelta(seconds=min(300,5*2**min(current.attempts,6)))
        current.save()


def process(job):
    try:
        order=resolve_publication_order(job.order_id,(job.pk,job.lease_token))
        # The accepted command stores both effective and real operator identities.
        validate_people([job.operator.get('userId',''),job.operator.get('actorUserId','')])
        from .models import ProcurementReleaseCommand
        replay=ProcurementReleaseCommand.objects.filter(order=order,operation_id=job.pk).select_related('release').first()
        if replay:
            finish(job,'published',release=replay.release); return
        back = current_open_return(order)
        resolution = confirmed_resolution(order, back) if back else None
        if not resolution and order.procurement_returns.filter(status__in=['open','resubmitted']).exists():
            finish(job,'waiting_return',issues=[{'message':'采购已退回，请填写处理说明后明确重新提交','field':'returnResolution'}]); return
        prepared,issues=bootstrap(order)
        needed=any(r['requiresProcurement'] for r in prepared['lines'])
        if not needed: issues=[]
        if needed and not issues:
            request=SimpleNamespace(auth_user_id=job.operator['userId'],auth_actor_user_id=job.operator['actorUserId'],_procurement_background=True)
            # Same strict validation as manual preparation, before taking locks.
            prepared=build_preparation(request,order,{k:v for k,v in prepared.items() if k!='sourceSignature'})
            saved=ProcurementPreparation.objects.filter(order=order).first()
            if saved and saved.data.get('sourceSignature')==prepared['sourceSignature']:
                old_lines={r['sourceLineId']:r for r in saved.data.get('lines',[])}
                for row in prepared['lines']:
                    prior=old_lines.get(row['sourceLineId'],{})
                    old_match=prior.get('productMatch',{})
                    new_match=row.get('productMatch',{})
                    evidence=('original','final','sourceProductRevision','explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed')
                    if old_match.get('confirmedAt') and all(old_match.get(k)==new_match.get(k) for k in evidence):
                        row['productMatch']=old_match
        with transaction.atomic():
            locked=resolve_publication_order(order.pk,(job.pk,job.lease_token),lock=True)
            current=ProcurementPreparation.objects.filter(order=locked).first()
            if current is None or current.data!=prepared:
                ProcurementPreparation.objects.update_or_create(order=locked,defaults={'data':prepared,'updated_by':job.operator})
                # Advance the existing optimistic browser version as defaults change.
                locked._procurement_auto_preparation=True
                locked.save(update_fields=['updated_at'])
            job.source_signature=fingerprint(locked)
            job.source_updated_at=locked.updated_at
            Job.objects.filter(pk=job.pk,lease_token=job.lease_token).update(source_signature=job.source_signature,source_updated_at=job.source_updated_at,updated_at=timezone.now())
        if not needed:
            issues = [{'message': '本单无需采购，请在采购对接撤回已发布的采购需求', 'field': 'requiresProcurement'}] if resolution else []
            finish(job,'not_required',issues=issues); return
        if issues:
            finish(job,'waiting_data',issues=issues); return
        from .releases import publish
        # Re-read the order's optimistic version after preparation; stage-only
        # changes can advance it without changing the accepted source digest.
        order.refresh_from_db()
        command={'operationId':str(job.pk),'expectedUpdatedAt':job.source_updated_at.isoformat(),'action':'upsert','reason':''}
        if resolution:
            command['returnResolution'] = resolution
        # No browser roles fabricated. resolve_publication_order fences the
        # already-authorized command in the common publication transaction.
        release,_=publish(request,order.pk,command,_job_context=(job.pk,job.lease_token))
        finish(job,'published',release=release)
    except BridgeError as exc:
        if exc.code=='AUTO_JOB_STALE': return
        transient=exc.status>=500 or exc.code=='VERSION_CONFLICT'
        finish(job,'retry' if transient else 'waiting_data',issues=[{'message':str(exc),**exc.detail}],error=str(exc))
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception('自动下发采购失败 job=%s',job.pk)
        finish(job,'retry',error=f'{type(exc).__name__}: {exc}')


def tick(*,limit=5):
    count=0
    for _ in range(limit):
        job=claim()
        if job is None: break
        process(job); count+=1
    return count


def status(order, latest, projection, current_return=None):
    job=Job.objects.filter(order=order).order_by('-generation').first()
    state=job.status if job else 'not_confirmed' if not enabled(order) else 'not_enqueued'
    receipt=projection.receipt if projection else {}
    published_return = bool(current_return and latest and current_return.latest_resubmission_id == latest.pk)
    if latest and latest.action=='upsert' and (not job or job.status=='published' or published_return):
        state='intake_failed' if receipt.get('releaseId')==str(latest.pk) and receipt.get('status') in ('blocked','change_required') else 'integrated' if receipt.get('releaseId')==str(latest.pk) and receipt.get('status') in ('applied','replayed') else 'published'
    waiting_confirmation = False
    if current_return and current_return.status=='open':
        if has_split_reset(order, current_return):
            waiting_confirmation = not bool(confirmed_resolution(order, current_return))
            if waiting_confirmation:
                state = 'waiting_split_confirmation'
        else:
            state = 'waiting_return'
    elif current_return and current_return.status=='resubmitted' and state=='integrated':
        state = 'pending_review'
    return {'enabled':True,'jobId':str(job.pk) if job else None,'generation':str(job.generation) if job else None,
        'state':state,'issues':job.issues if job else [],'lastError':job.last_error if job else '',
        'updatedAt':job.updated_at.isoformat() if job else None,
        'canRetry':bool(not waiting_confirmation and not published_return and job and job.status in ('retry','waiting_data'))}


def retry(request,order_id,data):
    from .protocol import ident
    obj(data,['expectedUpdatedAt','operationId']); ident(data['operationId'],'operationId')
    with transaction.atomic():
        order=order_for(request,order_id,write=True,lock=True)
        replay=Job.objects.filter(pk=data['operationId'],order=order).first()
        if replay:
            require(replay.command_signature==digest(data),'相同操作号对应不同重试内容','IDEMPOTENCY_CONFLICT',409)
            return replay
        revision(order,data['expectedUpdatedAt'])
        require(enabled(order),'请先确认拆单且保持订单可办理','SPLIT_NOT_CONFIRMED',409)
        # Operation UUID is persisted as its own command generation; retry of
        # the same operation returns that job even after worker completion.
        require(not Job.objects.filter(pk=data['operationId']).exists(),'操作号已用于其他订单','IDEMPOTENCY_CONFLICT',409)
        current=Job.objects.filter(order=order).order_by('-generation').first()
        if confirmation_operator(order) and current and current.source_signature == fingerprint(order):
            require(current.status in ('pending', 'running', 'retry', 'waiting_data'),
                    '采购退回重提已处理，请刷新状态', 'AUTO_JOB_NOT_RETRYABLE', 409)
            if current.status in ('retry', 'waiting_data'):
                current.status = 'pending'
                current.next_attempt_at = timezone.now()
                current.save(update_fields=['status', 'next_attempt_at', 'updated_at'])
            return current
        active_return = order.procurement_returns.filter(status='resubmitted').order_by('-event__result_version').first()
        require(not active_return or not has_split_reset(order, active_return),
                '采购需求已重提，请刷新采购接入状态', 'AUTO_JOB_NOT_RETRYABLE', 409)
        require(not current or current.status not in ('pending','running'), '任务正在处理，请刷新状态','AUTO_JOB_BUSY',409)
        Job.objects.filter(order=order,status__in=ACTIVE).update(status='superseded',lease_token=None,lease_until=None,updated_at=timezone.now())
        return Job.objects.create(id=data['operationId'],order=order,generation=current.generation+1 if current else 1,
            source_signature=fingerprint(order),command_signature=digest(data),source_updated_at=order.updated_at,
            operator=confirmation_operator(order) or actor(request))
