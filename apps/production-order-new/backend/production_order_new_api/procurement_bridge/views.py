import json
import hashlib
from functools import wraps
from django.http import JsonResponse,FileResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from ..services import DomainError
from ..api.sales_records import SalesRecordError
from ..org_client import AuthOrgClientError
from .protocol import BridgeError, require, VERSION, FEATURES
from .transport import authorize
from .models import ProcurementRelease, ProcurementProjection, ProcurementPreparation, ProcurementReturn
from .preparation import order_for, source_rows, catalog, save_preparation
from .releases import publish, page, summary
from .inbound import accept


def endpoint(methods):
    def decorate(fn):
        @csrf_exempt
        @require_http_methods(methods)
        @wraps(fn)
        def wrapped(request,*args,**kwargs):
            try:
                response=fn(request,*args,**kwargs)
                response['Cache-Control']='private, no-store'
                return response
            except (BridgeError,DomainError,SalesRecordError,AuthOrgClientError) as exc:
                return JsonResponse({'ok':False,'code':getattr(exc,'code','SOURCE_UNAVAILABLE'),'error':str(exc),
                    'detail':{**(getattr(exc,'detail',None) or {}),'requestId':request.headers.get('X-Request-Id','')[:64]}},status=getattr(exc,'status',getattr(exc,'status_code',503)))
        return wrapped
    return decorate


def body(request):
    require(len(request.body)<=8*1024*1024,'请求超过容量限制','PAYLOAD_TOO_LARGE',413)
    try: data=json.loads(request.body)
    except (ValueError,UnicodeError): raise BridgeError('JSON 格式无效')
    require(isinstance(data,dict),'请求须为对象')
    return data


@endpoint(['GET','POST'])
def internal(request,action,release_id=None,attachment_id=None):
    caller=authorize(request)
    if action in ('receipts','intake-events'):
        require(request.method=='POST','请求方法不支持','METHOD_NOT_ALLOWED',405)
        result,created=accept(body(request),'receipt' if action=='receipts' else 'intake')
        return JsonResponse({'ok':True,'item':result},status=201 if created else 200)
    require(request.method=='GET','请求方法不支持','METHOD_NOT_ALLOWED',405)
    if action=='capabilities':return JsonResponse({'ok':True,'contractVersion':VERSION,'features':FEATURES,'limits':{'pageSize':100,'linesPerRelease':500,'attachmentsPerRelease':100}})
    if action in ('releases','changes') and release_id is None:return JsonResponse(page(request,action,caller))
    row=ProcurementRelease.objects.filter(pk=release_id).first()
    require(row is not None,'发布版本不存在','SOURCE_NOT_FOUND',404)
    if action=='attachment':
        file=row.files.filter(attachment_id=attachment_id).first()
        require(file is not None,'本版本无权读取该原件','ATTACHMENT_NOT_FOUND',404)
        from ..api.sales_records import _attachment_root
        root=_attachment_root();path=(root/file.storage_key).resolve()
        require(root in path.parents and path.is_file(),'原件不存在','ATTACHMENT_NOT_FOUND',404)
        with path.open('rb') as content: checksum=hashlib.file_digest(content,'sha256').hexdigest()
        require(checksum==file.metadata['sha256'] and path.stat().st_size==int(file.metadata['size']),'原件校验失败','SNAPSHOT_CONFLICT',409)
        return FileResponse(path.open('rb'),as_attachment=True,filename=file.metadata['filename'],content_type=file.metadata['contentType'])
    return JsonResponse({'ok':True,'item':row.snapshot})


def return_info(row):
    return {'returnId':str(row.pk),'returnVersion':str(row.version),'status':row.status,'original':row.original,
            'originalRelease':row.event.release.snapshot,'history':row.history,'latestResubmission':str(row.latest_resubmission_id) if row.latest_resubmission_id else None,
            'supersededBy':str(row.superseded_by) if row.superseded_by else None}


@endpoint(['GET','POST','PUT'])
def browser(request,order_id,action,return_id=None):
    order=order_for(request,order_id,write=request.method!='GET')
    if action=='auto-release-retry' and request.method=='POST':
        from .automatic import retry
        retry(request,order.pk,body(request))
    elif action=='releases' and request.method=='POST':
        row,created=publish(request,order.pk,body(request));return JsonResponse({'ok':True,'item':summary(row)},status=201 if created else 200)
    elif action=='preparation' and request.method=='PUT':
        save_preparation(request,order.pk,body(request));order.refresh_from_db()
    elif request.method!='GET':raise BridgeError('请求方法不支持','METHOD_NOT_ALLOWED',405)
    if action=='products':return JsonResponse(catalog(request.GET.dict()))
    if action=='returns':
        query=ProcurementReturn.objects.filter(order=order).select_related('event__release').order_by('-occurred_at','id')
        if return_id:
            row=query.filter(pk=return_id).first();require(row is not None,'退回记录不存在','NOT_FOUND',404)
            return JsonResponse({'ok':True,'item':return_info(row)})
        try:size=int(request.GET.get('pageSize','20'));page_no=int(request.GET.get('page','1'))
        except ValueError:raise BridgeError('分页参数无效')
        require(size in (20,50,100) and page_no>=1,'分页参数无效');total=query.count()
        return JsonResponse({'ok':True,'items':[return_info(row) for row in query[(page_no-1)*size:page_no*size]],
            'page':page_no,'pageSize':size,'total':total,'totalPages':(total+size-1)//size})
    latest=order.procurement_releases.order_by('-revision').first()
    projection=ProcurementProjection.objects.filter(order=order).first()
    prep=ProcurementPreparation.objects.filter(order=order).first()
    from ..services.order_stage_access import can_enter_order
    current_return=order.procurement_returns.filter(status__in=['open','resubmitted']).order_by('-event__result_version').first()
    from .split_return import has_split_reset
    current_return_info = {**return_info(current_return), 'splitReset': has_split_reset(order, current_return)} if current_return else None
    from .automatic import status as auto_status
    return JsonResponse({'ok':True,'item':{'features':{'automaticProcurementRelease':True},'automaticRelease':auto_status(order,latest,projection,current_return),'sourceOrderId':str(order.pk),'updatedAt':order.updated_at.isoformat(),
        'defaults':{'companySubjectId':order.crm_company_entity_id,'companyName':order.seller_name,
            'requesterUserId':order.owner_user_id,'documentDate':order.created_at.date().isoformat()},
        'availableAttachments':[{'attachmentId':str(a.pk),'filename':a.name,'contentType':a.content_type} for a in order.stored_attachments.filter(deleted_at__isnull=True)],
        'canPublish':can_enter_order(request,order) and not order.deleted_at and not order.archived_at and order.lifecycle not in ('cancelled','completed'),'contractVersion':VERSION,'preparation':prep.data if prep else None,
        'sourceLines':source_rows(order),'latestRelease':summary(latest) if latest else None,
        'receipt':projection.receipt if projection else None,'intake':projection.intake if projection else None,
        'progress':projection.progress if projection else None,'lastReconciledAt':projection.last_reconciled_at.isoformat() if projection and projection.last_reconciled_at else None,
        'syncError':projection.last_error if projection else '', 'currentReturn':current_return_info}})
