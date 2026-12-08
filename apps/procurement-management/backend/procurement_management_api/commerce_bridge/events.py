"""Transactional business events. No network operations or user impersonation."""
from functools import wraps
from types import SimpleNamespace
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from ..shared.errors import DomainError
from ..shared.serializers import wire
from .protocol import BridgeError, require, digest, ident, obj, text
from .models import CommerceSource, CommerceDelivery, CommerceReturn, CommerceCommand

SERVICE = SimpleNamespace(user_id='service:commerce-sync',actor_user_id='procurement-management-backend',is_proxy=False)


def require_unexecuted(task):
    require(not task.received_at and not task.assignments.filter(received_at__isnull=False).exists(),
            '已有产品接收，须走正式变更','SOURCE_RECEIVED',409)
    # Relations are checked at the product boundary, including BOM, reservations,
    # purchases, production and settlement, regardless of whole-task timestamps.
    allowed={'TaskProductSource','TaskAssignment','CommerceLineMapping'}
    for product in task.products.select_for_update().order_by('id'):
        for relation in product._meta.related_objects:
            if relation.related_model.__name__ in allowed: continue
            if relation.related_model.objects.filter(**{relation.field.name:product}).exists():
                raise BridgeError('产品存在业务引用，须走正式变更','SOURCE_IN_USE',409,line=str(product.pk))
    require(task.status not in ('archived','completed','closed'),'任务已归档，须人工处理','SOURCE_IN_USE',409)
    # Task-level contracts and execution facts may have no product FK.
    allowed_tasks={'TaskProduct','TaskSource','TaskProductSource','TaskAssignment','IntakeReview','SourceChangeRequest',
                   'CommerceSource','CommerceCommand','TaskFlowCommand'}
    for relation in task._meta.related_objects:
        if relation.related_model.__name__ in allowed_tasks: continue
        if relation.related_model.objects.filter(**{relation.field.name:task}).exists():
            raise BridgeError('任务存在执行引用，须走正式变更','SOURCE_IN_USE',409)


def allocate(source,kind,payload):
    source.result_version+=1
    source.progress_version+=1;source.as_of=timezone.now()
    event_id=uuid4()
    payload={**payload,'operationId':str(event_id),'resultVersion':str(source.result_version)}
    if kind=='intake':payload['eventId']=str(event_id)
    delivery=CommerceDelivery.objects.create(id=event_id,source=source,kind=kind,result_version=source.result_version,payload=payload)
    source.save()
    return delivery


def identity(source,release=None):
    release=release or source.snapshot
    return {'sourceOrderId':str(source.pk),'releaseId':release['releaseId'],'sourceRevision':release['sourceRevision'],
        'contentSignature':release['contentSignature'],'procurementDocumentId':str(source.document_id) if source.document_id else None,
        'procurementTaskId':str(source.task_id) if source.task_id else None,'procurementTaskNumber':source.task.number if source.task_id else ''}


def receipt(source,release,status,issues=None):
    previous=source.deliveries.filter(kind='receipt',payload__releaseId=release['releaseId'],payload__status=status,
        payload__issues=issues or [],payload__procurementTaskId=str(source.task_id) if source.task_id else None).order_by('-result_version').first()
    if previous:return previous
    return allocate(source,'receipt',{**identity(source,release),'status':status,'processedAt':timezone.now().isoformat(),'issues':issues or []})


def business_event(source,event_type,*,ctx=None,reason='',issues=None,origin='intake_review'):
    task=source.task; review=task.reviews.order_by('-round_no').first()
    require(review is not None,'缺少真实审批轮次','INTAKE_REVIEW_MISSING',409)
    status={'intake_reopened':'pending_review','intake_returned':'returned','intake_approved':'pending_receive',
            'intake_partially_received':'partially_received','intake_received':'received'}[event_type]
    operator=None if ctx is None else {'userId':ctx.user_id,'actorUserId':ctx.actor_user_id,'isProxy':ctx.is_proxy,
                                      'name':str(getattr(ctx,'user_name','') or ctx.user_id)}
    payload={**identity(source),'eventType':event_type,'intakeStatus':status,'reviewId':str(review.pk),
             'reviewRound':review.round_no,'occurredAt':timezone.now().isoformat(),'operator':operator}
    return_id=uuid4() if event_type=='intake_returned' else None
    previous=CommerceReturn.objects.select_for_update().filter(pk=source.current_return_id).first() if source.current_return_id else None
    if return_id:
        payload['return']={'returnId':str(return_id),'origin':origin,'reason':reason.strip(),'issues':issues or []}
        if previous:
            previous.status='superseded';previous.superseded_by=return_id;previous.version+=1;previous.save()
        source.current_return_id=return_id
    else:
        payload['relatedReturnId']=str(previous.pk) if previous else None
        if previous and event_type in ('intake_approved','intake_received','intake_partially_received'):
            previous.status='resolved';previous.version+=1;previous.save()
    delivery=allocate(source,'intake',payload)
    if return_id:CommerceReturn.objects.create(id=return_id,source=source,delivery=delivery,original=delivery.payload)
    source.intake_status=status;source.intake_version=delivery.result_version
    source.latest_review={'reviewId':str(review.pk),'reviewRound':review.round_no,'status':review.status,
                          'reason':review.reason,'reviewerUserId':review.reviewer_user_id,
                          'reviewedAt':review.reviewed_at.isoformat() if review.reviewed_at else None}
    source.save()
    return delivery


def validate_return(source,data):
    note=text(data.get('note'),'note',2000).strip()
    issues=data.get('issues',[])
    require(isinstance(issues,list) and len(issues)<=100,'最多100项退回问题')
    ids={r['sourceLineId'] for r in source.snapshot['payload']['lines']}
    for issue in issues:
        obj(issue,['code','field','sourceLineId','message'])
        for key,length in (('code',64),('field',255),('message',500)):text(issue[key],key,length,empty=key=='field')
        require(issue['sourceLineId'] is None or issue['sourceLineId'] in ids,'退回问题引用了其他来源行','SOURCE_LINE_INVALID',409)
    return note,issues


def commerce_intake(operation):
    def decorate(fn):
        @wraps(fn)
        def wrapped(ctx,pk,data):
            initial=CommerceSource.objects.filter(task_id=pk).first()
            if initial is None:return fn(ctx,pk,data)
            try:
                from ..access.permissions import visible_tasks
                from ..catalogs.models import Ledger
                if operation=='review':ctx.require_approve()
                else:ctx.require_business()
                require(visible_tasks(ctx).filter(pk=pk).exists(),'任务不存在或无权访问','NOT_FOUND',404)
                require(data.get('operationId'),'商务来源操作须提供操作号，请更新页面','OPERATION_ID_REQUIRED')
                ident(str(data['operationId']),'operationId')
                command_signature=digest(wire({'operation':operation,'data':data}))
                with transaction.atomic():
                    ledger=Ledger.objects.select_for_update().get(pk=initial.ledger_id)
                    require(ledger.enabled,'账套已停用','LEDGER_DISABLED',409)
                    source=CommerceSource.objects.select_for_update(of=('self',)).select_related('task').get(pk=initial.pk)
                    task=visible_tasks(ctx).select_for_update(of=('self',)).filter(pk=pk).first()
                    require(task is not None,'任务不存在或无权访问','NOT_FOUND',404)
                    command=CommerceCommand.objects.filter(task=task,operation_id=data['operationId']).first()
                    if command:
                        require(command.signature==command_signature,'相同操作号内容不同','IDEMPOTENCY_CONFLICT',409)
                        return task
                    is_return=operation=='source-change' or operation=='review' and data['decision']=='return'
                    if is_return:
                        require_unexecuted(task); note,issues=validate_return(source,data)
                    result=fn(ctx,pk,data)
                    command_result={}
                    if operation!='receive' or data.get('productIds')!=[]:
                        source.task=result
                        kind='intake_returned' if is_return else 'intake_approved' if operation=='review' else (
                            'intake_received' if result.status=='running' else 'intake_partially_received')
                        delivery=business_event(source,kind,ctx=ctx,reason=note if is_return else '',issues=issues if is_return else [],
                                                origin='before_receipt' if operation=='source-change' else 'intake_review')
                        command_result={'eventId':str(delivery.pk)}
                    CommerceCommand.objects.create(task=task,operation_id=data['operationId'],signature=command_signature,result=command_result)
                    return result
            except BridgeError as exc:
                raise DomainError(str(exc),code=exc.code,status=exc.status,detail=exc.detail) from exc
        return wrapped
    return decorate
