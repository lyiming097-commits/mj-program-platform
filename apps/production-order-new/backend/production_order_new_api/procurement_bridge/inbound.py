"""Durable receipt/event inbox; technical and business watermarks are separate."""
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .models import ProcurementRelease, ProcurementProjection, ProcurementInboundEvent, ProcurementReturn
from .protocol import *

RECEIPTS={'applied','replayed','ignored_older','blocked','change_required','withdrawn','cancelled'}
EVENTS={'intake_returned':'returned','intake_reopened':'pending_review','intake_approved':'pending_receive',
        'intake_partially_received':'partially_received','intake_received':'received'}
COMMON=['operationId','releaseId','sourceOrderId','sourceRevision','contentSignature','procurementDocumentId',
        'procurementTaskId','procurementTaskNumber','resultVersion']


def validate(data,kind):
    required=COMMON+(['status','processedAt','issues'] if kind=='receipt' else ['eventId','eventType','intakeStatus','reviewId','reviewRound','occurredAt','operator'])
    obj(data,required,[] if kind=='receipt' else ['return','relatedReturnId'])
    for key in ('operationId','releaseId','sourceOrderId'): ident(data[key],key)
    version(data['sourceRevision']); version(data['resultVersion'],'resultVersion')
    for key in ('procurementDocumentId','procurementTaskId'):
        if data[key] is not None: ident(data[key],key)
    text(data['procurementTaskNumber'],'procurementTaskNumber',100,empty=True)
    if kind=='receipt':
        require(data['status'] in RECEIPTS,'接入状态无效'); timestamp(data['processedAt'],'processedAt')
        require(isinstance(data['issues'],list) and len(data['issues'])<=100,'问题项过多')
        for issue in data['issues']:
            obj(issue,['code','field','sourceLineId','message','retryable'])
            text(issue['code'],'code',64);text(issue['message'],'message',1000)
            require(type(issue['retryable']) is bool,'retryable 须为布尔值')
        if data['status'] in ('applied','replayed'):
            require(data['procurementTaskId'] and data['procurementDocumentId'],'成功接入须包含采购身份')
    else:
        require(data['eventId']==data['operationId'],'业务事件与操作身份须一致')
        require(data['eventType'] in EVENTS and EVENTS[data['eventType']]==data['intakeStatus'],'业务事件状态不一致')
        ident(data['reviewId'],'reviewId'); require(type(data['reviewRound']) is int and data['reviewRound']>0,'审批轮次无效')
        timestamp(data['occurredAt'],'occurredAt')
        require(data['procurementTaskId'] and data['procurementDocumentId'],'业务事件缺少采购身份')
        if data['eventType']=='intake_reopened': require(data['operator'] is None,'后台重提不得冒充个人')
        else: operator(data['operator'],named=True)
        if data['eventType']=='intake_returned':
            back=obj(data.get('return'),['returnId','origin','reason','issues'])
            ident(back['returnId'],'returnId');text(back['reason'],'reason',2000)
            require(back['origin'] in ('intake_review','before_receipt'),'退回来源无效')
            require(isinstance(back['issues'],list) and len(back['issues'])<=100,'退回问题最多100项')
            for issue in back['issues']:
                obj(issue,['code','field','sourceLineId','message']);text(issue['code'],'code',64);text(issue['field'],'field',255,empty=True);text(issue['message'],'message',500)
        else:
            require('return' not in data,'此事件不能携带退回原文')
            if data.get('relatedReturnId'):ident(data['relatedReturnId'],'relatedReturnId')


def return_transition(row,status,entry,*,superseded_by=None):
    if row.status==status and (not superseded_by or row.superseded_by==superseded_by): return
    row.status=status;row.version+=1;row.superseded_by=superseded_by
    row.history=[*row.history,entry]; row.save()


def rebuild(projection):
    """Revisit pending dependencies in result order without lowering either head.

    The table is append-only. A late return is installed as history before a
    newer approval is reapplied, rather than erasing the newer approval.
    """
    events=list(ProcurementInboundEvent.objects.filter(order_id=projection.order_id).select_related('release').order_by('result_version'))
    # Only a successful technical receipt establishes the source mapping.
    for event in events:
        data=event.payload
        if event.kind=='receipt' and data.get('procurementTaskId') and data['status'] in ('applied','replayed'):
            task=data['procurementTaskId'];document=data['procurementDocumentId']
            require(not projection.task_id or str(projection.task_id)==task,'采购任务映射不一致','SNAPSHOT_CONFLICT',409)
            require(not projection.document_id or str(projection.document_id)==document,'采购来源映射不一致','SNAPSHOT_CONFLICT',409)
            projection.task_id=task;projection.document_id=document;projection.task_number=data['procurementTaskNumber']
    for event in events:
        data=event.payload
        if data.get('procurementTaskId') and projection.task_id:
            require(str(projection.task_id)==data['procurementTaskId'] and str(projection.document_id)==data['procurementDocumentId'],
                    '采购来源映射不一致','SNAPSHOT_CONFLICT',409)
        if event.kind=='receipt':
            if event.result_version>projection.receipt_version:
                projection.receipt_version=event.result_version
                # A late retry for an older publication cannot replace a newer
                # successfully applied source revision.
                if int(data['sourceRevision'])>=int(projection.receipt.get('sourceRevision','0')):projection.receipt=data
            if data['status'] in ('withdrawn','cancelled'):
                for back in ProcurementReturn.objects.filter(order_id=projection.order_id,status__in=['open','resubmitted']):
                    if back.event.release.revision<=int(data['sourceRevision']):
                        return_transition(back,'closed',{'action':'closed','receiptId':str(event.pk),'at':data['processedAt']})
            event.applied=True
        else:
            if not projection.task_id: continue
            if data['eventType']=='intake_returned':
                back,created=ProcurementReturn.objects.get_or_create(pk=data['return']['returnId'],defaults={
                    'order_id':projection.order_id,'event':event,'original':data,'occurred_at':parse_datetime(data['occurredAt']),
                    'history':[{'action':'returned','eventId':str(event.pk),'at':data['occurredAt']}]})
                require(back.event_id==event.pk,'同一退回身份出现不同事件','IDEMPOTENCY_CONFLICT',409)
                for previous in ProcurementReturn.objects.filter(order_id=projection.order_id,event__result_version__lt=event.result_version).exclude(status__in=['closed','superseded']):
                    return_transition(previous,'superseded',{'action':'superseded','returnId':str(back.pk),'at':data['occurredAt']},superseded_by=back.pk)
            related=data.get('relatedReturnId')
            if related:
                back=ProcurementReturn.objects.filter(pk=related,order_id=projection.order_id).first()
                if not back: continue
                if data['eventType'] in ('intake_approved','intake_partially_received','intake_received') and back.status not in ('closed','superseded'):
                    require(event.release.snapshot.get('returnResolution',{}).get('returnId')==related,'审批未关联重提版本','RETURN_VERSION_CONFLICT',409)
                    return_transition(back,'resolved',{'action':'resolved','eventId':str(event.pk),'at':data['occurredAt']})
            if event.result_version>projection.intake_version:
                projection.intake_version=event.result_version
                if int(data['sourceRevision'])>=int(projection.intake.get('sourceRevision','0')): projection.intake=data
            event.applied=True
        event.save(update_fields=['applied'])
    projection.save()


def accept(data,kind):
    validate(data,kind)
    payload_signature=digest(data)
    release=ProcurementRelease.objects.filter(pk=data['releaseId'],order_id=data['sourceOrderId'],revision=int(data['sourceRevision'])).first()
    require(release and release.content_signature==data['contentSignature'],'发布身份或摘要不匹配','SNAPSHOT_CONFLICT',409)
    if kind=='intake':require(release.action=='upsert','业务事件须对应有效需求版本')
    if kind=='intake' and data['eventType']=='intake_returned':
        line_ids={line['sourceLineId'] for line in release.snapshot['payload']['lines']}
        require(all(issue['sourceLineId'] is None or issue['sourceLineId'] in line_ids for issue in data['return']['issues']),
                '退回问题引用了其他订单或其他版本的执行行','SOURCE_LINE_INVALID',409)
    with transaction.atomic():
        # All writers use order → projection → return order, matching publish.
        from ..domain.sales_records import SalesOrderRecord
        order=SalesOrderRecord.objects.select_for_update().get(pk=release.order_id)
        projection,_=ProcurementProjection.objects.get_or_create(order=order)
        projection=ProcurementProjection.objects.select_for_update().get(order=order)
        replay=ProcurementInboundEvent.objects.filter(pk=data['operationId']).first()
        if replay:
            require(replay.signature==payload_signature,'同一操作号内容不同','IDEMPOTENCY_CONFLICT',409)
            return replay.response,False
        require(not ProcurementInboundEvent.objects.filter(order=order,result_version=int(data['resultVersion'])).exists(),
                '同一采购投影版本出现不同内容','RESULT_VERSION_CONFLICT',409)
        event=ProcurementInboundEvent.objects.create(operation_id=data['operationId'],order=order,release=release,
            result_version=int(data['resultVersion']),kind=kind,signature=payload_signature,payload=data)
        previous=projection.intake_version if kind=='intake' else projection.receipt_version
        previous_intake = projection.intake.get("eventId")
        rebuild(projection)
        if projection.intake.get("eventId") != previous_intake and projection.intake.get("eventType") == "intake_returned":
            from .split_return import current_open_return, restart_split
            back = current_open_return(order, projection)
            if back:
                restart_split(order, back)
        event.refresh_from_db()
        response={'eventId' if kind=='intake' else 'operationId':data['operationId'],'accepted':True,'resultVersion':data['resultVersion']}
        if kind=='intake':response['projectionApplied']=event.applied and event.result_version>previous
        event.response=response;event.save(update_fields=['response'])
        return response,True
