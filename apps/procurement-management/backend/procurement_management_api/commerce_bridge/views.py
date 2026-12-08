"""Restricted HTTP surface: source projections and product identity, no prices."""
import json
from django.db.models import Q
from django.db import transaction
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..catalogs.models import Ledger
from ..product_sync.models import ProductSyncBinding
from .models import CommerceSource, CommerceSyncState, CommerceInbox, CommerceLedgerMapping
from .protocol import BridgeError, require, obj, VERSION, FEATURES
from .transport import authorize
from .progress import source_progress, return_info
from .intake import intake_block_reason
from .refresh import request_refresh, refresh_status


def paged(request,query,serialize,*,extra=None):
    try:page=int(request.query_params.get('page',1));size=int(request.query_params.get('pageSize',20))
    except ValueError:raise BridgeError('分页参数无效')
    require(page>=1 and size in (20,50,100),'分页参数无效')
    total=query.count()
    return {'ok':True,'items':[serialize(row) for row in query[(page-1)*size:page*size]],'page':page,'pageSize':size,
            'total':total,'totalPages':(total+size-1)//size,**(extra or {})}


class BridgeView(APIView):
    def handle_exception(self,exc):
        if isinstance(exc,BridgeError):return Response({'ok':False,'code':exc.code,'error':str(exc),'detail':{**exc.detail,'requestId':self.request.headers.get('X-Request-Id','')[:64]}},status=exc.status)
        return super().handle_exception(exc)


class Internal(BridgeView):
    authentication_classes=[]
    permission_classes=[]

    def get(self,request,action,source_order_id=None):
        authorize(request)
        if action=='capabilities':return Response({'ok':True,'contractVersion':VERSION,'features':FEATURES,'limits':{'pageSize':100,'linesPerRelease':500,'attachmentsPerRelease':100}})
        if action=='catalog-products':
            query=ProductSyncBinding.objects.filter(status='ready',deleted=False,item__isnull=False).filter(Q(item__enabled=True)|Q(obsolete=True)).order_by('source_product_id')
            ids=request.query_params.get('ids')
            if ids:
                values=ids.split(',');require(len(values)<=500 and all(x.isdecimal() for x in values),'产品身份查询无效')
                query=query.filter(pk__in=values)
            codes=request.query_params.get('codes')
            if codes is not None:
                try: values=json.loads(codes)
                except (ValueError,TypeError): raise BridgeError('产品编码查询须为 JSON 数组')
                require(isinstance(values,list) and 0<len(values)<=500 and all(isinstance(x,str) and 0<len(x)<=255 for x in values),'产品编码查询无效')
                query=query.filter(source_snapshot__code__in=values)
            q=request.query_params.get('q','').strip()
            if q:query=query.filter(Q(source_snapshot__name__icontains=q)|Q(source_snapshot__code__icontains=q))
            def serialize(binding):
                row=binding.source_snapshot
                return {'productArchiveId':str(binding.pk),'productArchiveRevision':binding.observed_revision,
                    'itemCode':row['code'].strip(),'itemName':row['name'].strip(),'unit':row['unit'].strip(),
                    'model':row.get('model',''),'brand':row.get('brand',''),'obsolete':binding.obsolete,
                    'syncedAt':binding.synced_at.isoformat() if binding.synced_at else None}
            if codes is not None:
                # Return every exact candidate, including duplicates and obsolete
                # archives. Never mistake a truncated page for a unique match.
                rows=list(query[:5001])
                require(len(rows)<=5000,'精确编码候选过多，请缩小查询范围','PAYLOAD_TOO_LARGE',413)
                return Response({'ok':True,'items':[serialize(row) for row in rows],'exactCodes':True})
            if ids:return Response({'ok':True,'items':[serialize(row) for row in query]})
            return Response(paged(request,query,serialize))
        source=CommerceSource.objects.select_related('task').filter(pk=source_order_id).first()
        require(source is not None,'尚无该商务订单的接入记录','SOURCE_NOT_FOUND',404)
        meta={'progressVersion':str(source.progress_version),'asOf':source.as_of.isoformat() if source.as_of else None}
        if action=='progress':result={'ok':True,'item':source_progress(source)}
        elif action=='lines':result=paged(request,source.lines.filter(active=True).order_by('source_line_id'),lambda row:row.progress or {
            'sourceLineId':row.source_line_id,'taskProductId':str(row.task_product_id),'actualKitted':None,'kitReason':'后台正在核对'},extra=meta)
        elif action=='intake-returns':result=paged(request,source.returns.select_related('delivery').order_by('-occurred_at','id'),return_info,extra=meta)
        elif action=='events':
            # Reconciliation extension supplies the original immutable event
            # envelopes, including receipts needed before business projections.
            result=paged(request,source.deliveries.order_by('result_version'),lambda row:{'kind':row.kind,'payload':row.payload},extra=meta)
        else:raise BridgeError('接口不存在','NOT_FOUND',404)
        require(CommerceSource.objects.filter(pk=source.pk,progress_version=source.progress_version).exists(),
                '读取期间采购进度已变化，请重新核对','VERSION_CONFLICT',409,retryable=True)
        return Response(result)


class Configuration(BridgeView):
    def get(self,request):
        ctx=context(request);require(ctx.can_manage_settings,'需要应用管理员权限','APP_ADMIN_REQUIRED',403)
        state=CommerceSyncState.objects.filter(pk='v1').first()
        return Response({'ok':True,'item':{'enabled':True,'automaticIntake':True,'intakeBlockedReason':intake_block_reason(),
            'checkpoint':str(state.checkpoint) if state else '0',
            'lastSuccessAt':state.last_success_at.isoformat() if state and state.last_success_at else None,
            'lastError':state.last_error if state else '',
            'ledgers':[{'id':str(row.pk),'name':row.name,'companySubjectId':row.subject_id} for row in Ledger.objects.filter(enabled=True).exclude(subject_id='').order_by('name','id')],
            'mappings':[{'companySubjectId':row.company_subject_id,'ledgerId':str(row.ledger_id),'ledgerName':row.ledger.name} for row in CommerceLedgerMapping.objects.select_related('ledger').order_by('company_subject_id')],
            'blockedCount':CommerceInbox.objects.filter(status__in=['blocked','change_required']).count()}})

    def post(self,request):
        ctx=context(request);require(ctx.can_manage_settings,'需要应用管理员权限','APP_ADMIN_REQUIRED',403)
        data=obj(request.data,['mappings'],['enabled'])
        require(type(data.get('enabled', True)) is bool and isinstance(data['mappings'],list),'同步配置格式无效')
        require(data.get('enabled', True),'商务来源已改为自动接入，请刷新并使用配套客户端','COMMERCE_CLIENT_UPDATE_REQUIRED',409)
        seen=set();rows=[]
        for row in data['mappings']:
            obj(row,['companySubjectId','ledgerId']);require(row['companySubjectId'] not in seen,'主体映射重复');seen.add(row['companySubjectId'])
            ledger=Ledger.objects.filter(pk=row['ledgerId'],enabled=True,subject_id=row['companySubjectId']).first()
            require(ledger is not None,'映射须为该主体的有效账套','LEDGER_MAPPING_REQUIRED',409);rows.append((row,ledger))
        with transaction.atomic():
            CommerceSyncState.objects.get_or_create(key='v1')
            CommerceSyncState.objects.select_for_update().get(pk='v1')
            for row,ledger in rows:
                require(not CommerceSource.objects.filter(snapshot__payload__companySubjectId=row['companySubjectId'],ledger__isnull=False).exclude(ledger=ledger).exists(),
                        '主体已有接入任务，不能改变账套归属','LEDGER_MAPPING_REQUIRED',409)
                CommerceLedgerMapping.objects.update_or_create(company_subject_id=row['companySubjectId'],defaults={'ledger':ledger,'updated_by_user_id':ctx.user_id})
            CommerceLedgerMapping.objects.exclude(company_subject_id__in=seen).delete()
        return self.get(request)


class RefreshRequest(BridgeView):
    def post(self, request):
        context(request).require_business()
        obj(request.data, [])
        generation = request_refresh()
        return Response({'ok': True, 'item': {'generation': str(generation)}}, status=202)


class RefreshStatus(BridgeView):
    def get(self, request, generation):
        context(request).require_business()
        status = refresh_status(generation)
        return Response({'ok': True, 'item': {'status': status}}, headers={'Cache-Control': 'no-store'})


class Retry(BridgeView):
    def post(self,request,release_id):
        ctx=context(request);require(ctx.can_manage_settings,'需要应用管理员权限','APP_ADMIN_REQUIRED',403)
        row=CommerceInbox.objects.filter(pk=release_id).first();require(row,'接入记录不存在','NOT_FOUND',404)
        require(row.status=='blocked','正式变更冲突不能自动覆盖','CHANGE_REQUIRED',409)
        CommerceInbox.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now())
        return Response({'ok':True,'item':{'releaseId':str(row.pk),'status':row.status}})


class TaskBridge(BridgeView):
    def get(self,request,task_id):
        from ..access.permissions import visible_tasks
        ctx=context(request)
        require(visible_tasks(ctx).filter(pk=task_id).exists(),'任务不存在或无权访问','NOT_FOUND',404)
        source=CommerceSource.objects.select_related('task').filter(task_id=task_id).first()
        require(source is not None,'该任务没有商务发布来源','SOURCE_NOT_FOUND',404)
        return Response({'ok':True,'item':source_progress(source),
            'lines':[{'sourceLineId':row.source_line_id,'taskProductId':str(row.task_product_id),
                'itemName':row.snapshot['itemName']} for row in source.lines.filter(active=True).order_by('source_line_id')],
            'returns':[return_info(row) for row in source.returns.select_related('delivery').order_by('-occurred_at','id')[:100]]})


class Inbox(BridgeView):
    def get(self,request):
        ctx=context(request);require(ctx.can_manage_settings,'需要应用管理员权限','APP_ADMIN_REQUIRED',403)
        return Response(paged(request,CommerceInbox.objects.filter(status__in=['blocked','change_required']).order_by('created_at','release_id'),
            lambda row:{'releaseId':str(row.pk),'sourceOrderId':str(row.source_order_id),'sourceRevision':str(row.revision),
                'sourceOrderNumber':row.summary.get('sourceOrderNumber',''),'status':row.status,'error':row.error,'attempts':row.attempts}))
