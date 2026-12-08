"""Release quota only after execution freeze and warehouse inactive-source acknowledgement."""
from uuid import UUID,uuid5
from types import SimpleNamespace
from decimal import Decimal
from django.db import transaction
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import check_version,touch
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingPublication
from .models import ProductionReleaseBatch,ProductionBridgeDelivery
from .delivery import enqueue
from .transport import call
from .warehouse_bridge import refresh_materials

ACTOR=SimpleNamespace(user_id='service:production-scheduling')


def begin(ctx,batch,data):
    old=batch.progress_snapshot.get('cancellation')
    if old and old['operationId']==str(data['operationId']):
        require(old['reason']==data['reason'],'操作 ID 已用于其他内容',status=409)
        return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version)}
    # Both network reads precede the local scope transaction.
    remote=call('batch-status',{'operationId':str(uuid5(data['operationId'],'status')),'batchId':str(batch.pk)})
    facts=refresh_materials({'operationId':str(data['operationId']),'batchId':str(batch.pk)})
    require(no_consumption(facts['facts']),'已有实领或仓储事实，不能直接撤销',code='EXECUTION_LOCKED',status=409)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        batch=ProductionReleaseBatch.objects.select_for_update().select_related('intent').get(pk=batch.pk)
        old=batch.progress_snapshot.get('cancellation')
        if old and old['operationId']==str(data['operationId']):
            require(old['reason']==data['reason'],'操作 ID 已用于其他内容',status=409)
            return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version)}
        check_version(batch,data['expectedVersion'])
        require(batch.status=='accepted','须先确认生产排程已接收，才能申请撤销',status=409)
        require(all(not x.task.completed_quantity and not x.task.handed_quantity and not x.task.warehouse_requests.exists() for x in batch.executions.select_related('task')),'已有生产或仓储记录，不能撤销',status=409)
        delivery=enqueue('cancel-prepare',{'batchId':str(batch.pk),'expectedVersion':remote['version'],'taskVersions':remote['taskVersions'],
            'reason':data['reason'],'actor':{'userId':ctx.user_id,'actorUserId':ctx.actor_user_id}},ctx.user_id,ident=data['operationId'])
        batch.status='cancelling';batch.progress_snapshot={**batch.progress_snapshot,'cancellation':{'operationId':str(data['operationId']),'reason':data['reason'],'phase':'freeze','deliveryId':str(delivery.pk)}}
        batch.intent.status='paused';touch(batch.intent,ctx);touch(batch,ctx)
        return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version)}


def no_consumption(facts):
    return all(not f.get('hasActualConsumption') and not any(Decimal(str(m.get('consumedQuantity','0')))>0 for m in f.get('materials',[]))
        and not any(Decimal(str(r.get('warehouseSnapshot',{}).get('facts',{}).get('registeredQuantity','0')))>0 for r in f.get('warehouseRequests',[])) for f in facts.values())


def advance(ident):
    batch=ProductionReleaseBatch.objects.select_related('intent__product__task','intent__run').get(pk=ident)
    state=batch.progress_snapshot['cancellation']
    delivery=ProductionBridgeDelivery.objects.get(pk=state['deliveryId'])
    if delivery.status=='rejected' and state['phase']=='freeze':
        with transaction.atomic():
            Ledger.objects.select_for_update().get(pk=batch.ledger_id)
            batch=ProductionReleaseBatch.objects.select_for_update().get(pk=ident)
            if batch.progress_snapshot.get('cancellation')!=state:return
            state.update(phase='rejected',error=delivery.error)
            batch.status='accepted';batch.progress_snapshot={**batch.progress_snapshot,'cancellation':state};touch(batch,ACTOR)
        return
    if delivery.status!='sent':return
    if state['phase']=='warehouse':
        publications=ProductionFeedingPublication.objects.filter(task__external_batch_id=ident)
        if publications.exclude(status='ready').exists():return
        live=refresh_materials({'operationId':str(uuid5(batch.pk,'cancel-material-check')),'batchId':str(ident)})
        require(no_consumption(live['facts']),'仓储存在实际领料，撤销保留冻结状态，请核对',code='EXECUTION_LOCKED',status=409)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        batch=ProductionReleaseBatch.objects.select_for_update().get(pk=ident)
        require(batch.progress_snapshot['cancellation']==state,'撤销状态已变化，请重试',status=409)
        if state['phase']=='freeze':
            state['phase']='warehouse'
            for publication in ProductionFeedingPublication.objects.filter(task__external_batch_id=ident):
                publication.status='pending';touch(publication,ACTOR)
        elif state['phase']=='warehouse':
            final=enqueue('cancel-finalize',{'batchId':str(ident),'materialProof':True,'cancellationOperationId':state['operationId']},ident=uuid5(UUID(state['operationId']),'finalize'))
            state.update(phase='finalize',deliveryId=str(final.pk))
        elif state['phase']=='finalize':
            batch.status='cancelled';state['phase']='complete'
            for task in WorkshopTask.objects.filter(external_batch_id=ident):task.status='cancelled';touch(task,ACTOR)
            if batch.assembly_target_id:
                from ..assembly.models import AssemblySheet
                AssemblySheet.objects.filter(lines__workshop_tasks__external_batch_id=ident).update(status='cancelled')
        elif state['phase']=='abort':
            batch.status='accepted';state['phase']='resumed'
            for publication in ProductionFeedingPublication.objects.filter(task__external_batch_id=ident):
                publication.status='pending';touch(publication,ACTOR)
        batch.progress_snapshot={**batch.progress_snapshot,'cancellation':state};touch(batch,ACTOR)


def resume(ctx,batch,data):
    """Resume frozen jobs without freeing any quantity or material allowance."""
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        batch=ProductionReleaseBatch.objects.select_for_update().get(pk=batch.pk)
        state=dict(batch.progress_snapshot.get('cancellation') or {})
        if state.get('resumeOperationId')==str(data['operationId']):
            return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version)}
        check_version(batch,data['expectedVersion'])
        require(batch.status=='cancelling' and state.get('phase') in ('freeze','warehouse'),'当前阶段不能恢复执行',status=409)
        delivery=ProductionBridgeDelivery.objects.get(pk=state['deliveryId'])
        require(delivery.status=='sent','须先确认生产排程已冻结，请等待重试完成',status=409)
        command=enqueue('cancel-abort',{'batchId':str(batch.pk),'cancellationOperationId':state['operationId'],
            'actor':{'userId':ctx.user_id,'actorUserId':ctx.actor_user_id},'reason':data['reason']},ctx.user_id,ident=data['operationId'])
        state.update(phase='abort',deliveryId=str(command.pk),resumeOperationId=str(data['operationId']))
        batch.progress_snapshot={**batch.progress_snapshot,'cancellation':state};touch(batch,ctx)
        return {'batchId':str(batch.pk),'status':batch.status,'version':str(batch.row_version)}
