"""Execution writes are local; external material facts are refreshed before commands."""
from decimal import Decimal
from uuid import uuid5
from django.db import transaction
from ..shared.errors import require
from ..shared.services import touch
from ..shared.serializers import wire
from ..workshops.models import WorkshopCommand
from .models import ProductionIntegratedExecution, ProductionBridgeDelivery
from .delivery import enqueue, deliver
from .transport import call


def emit(task,ctx):
    if task.plan_details.get('preparationPending'):
        return  # No procurement execution mapping exists for a planning-only job.
    relation=ProductionIntegratedExecution.objects.filter(task=task).first()
    if not relation:return
    relation.progress_revision+=1;relation.save()
    enqueue('progress',wire({'batchId':str(relation.batch_id),'taskId':str(task.pk),'revision':relation.progress_revision,
        'quantity':str(task.quantity),'completedQuantity':str(task.completed_quantity),'handedQuantity':str(task.handed_quantity),
        'operationTotals':task.operation_totals,'cycle':task.cycle,'status':task.status,
        'plan':{k:task.plan_details[k] for k in ('plannedStart','plannedEnd') if k in task.plan_details},
        'actor':{'userId':ctx.user_id,'actorUserId':getattr(ctx,'actor_user_id',ctx.user_id)}}),ctx.user_id,
        ident=uuid5(task.pk,'progress:'+str(relation.progress_revision)))


def refresh(task,operation_id):
    require(not task.plan_details.get('preparationPending'), '请先在来源任务单补齐工艺与耗料工序；当前任务仅可人工排程',
            code='EXECUTION_PREPARATION_REQUIRED', status=409)
    relation=ProductionIntegratedExecution.objects.select_related('batch').filter(task=task).first()
    if not relation or WorkshopCommand.objects.filter(ledger_id=task.ledger_id,operation_id=operation_id).exists():return
    from ..task_handoff.models import ReceivedProductionLine
    incoming = ReceivedProductionLine.objects.select_related('registration').filter(batch=relation.batch).first()
    if incoming:
        require(incoming.active and incoming.dispatch.status == 'received', '来单已撤回或正在撤回', status=409)
        if not incoming.registration_id or incoming.registration.status != 'sent':
            require(incoming.registration_id, '采购用料映射尚未确认', code='EXECUTION_REGISTRATION_PENDING', status=409)
            require(deliver(incoming.registration_id) is not None, '采购用料映射尚未确认，暂不能执行，请稍后重试', code='EXECUTION_REGISTRATION_PENDING', status=503)
    # Deliver preceding reports/rework first so procurement kitting cannot use old progress.
    deliveries=ProductionBridgeDelivery.objects.exclude(status='sent').filter(action='progress',
        payload__batchId__in=[str(x) for x in relation.batch.binding.batches.values_list('id',flat=True)]).order_by('created_at','id')
    for delivery in deliveries:
        result=deliver(delivery.pk)
        require(result is not None,'执行进度尚未同步，暂不能核对材料，请稍后重试',code='PROGRESS_SYNC_PENDING',status=503)
    facts=call('materials/read',{'operationId':str(operation_id),'batchId':str(relation.batch_id)})
    from .ingress import dispatch
    dispatch('materials',{**facts,'operationId':str(uuid5(operation_id,'materials:'+str(facts['revision'])))})


def readiness(task):
    if task.plan_details.get('preparationPending'):
        return {'required': True, 'state': 'blocked', 'readyQuantity': '0',
                'reasons': ['工艺与耗料工序待补齐，当前任务仅可人工排程'], 'materials': []}
    snapshot=task.plan_details.get('integrationMaterial')
    if not snapshot:
        return {'required':True,'state':'waiting','readyQuantity':'0','reasons':['尚未读取有效材料事实，请刷新或办理时重试'],'materials':[]}
    if snapshot.get('sourceActive') is not True:
        return {**snapshot,'required':True,'state':'blocked','readyQuantity':'0','reasons':['采购来源已冻结或失效，不能继续办理']}
    if task.assembly_line_id and 'assemblyKitQuantity' in snapshot:
        used=sum((t.completed_quantity for t in task.__class__.objects.filter(assembly_line__target_id=task.assembly_line.target_id).exclude(pk=task.pk).exclude(status='cancelled')),Decimal(0))
        snapshot={**snapshot,'readyQuantity':str(min(Decimal(snapshot['readyQuantity']),max(Decimal(0),Decimal(snapshot['assemblyKitQuantity'])-used)))}
    return {**snapshot,'required':True}


def warehouse_request(ctx,task,data):
    from ..workshops.receipt_progress import require_workshop_execution
    require_workshop_execution(task)
    relation=ProductionIntegratedExecution.objects.filter(task=task).first()
    require(relation,'仓储适配尚未接通',code='INTEGRATION_NOT_CONFIGURED',status=409)
    from ..workshops.task_services import require_execution
    from ..shared.services import check_version
    require_execution(ctx,task);check_version(task,data['expectedVersion'])
    require(not task.successors.exists() and task.status=='handed_off','仅末道完成交接后可申请入库',status=409)
    delivery=enqueue('warehouse-command',{'batchId':str(relation.batch_id),'taskId':str(task.pk),
        'actor':{'userId':ctx.user_id,'actorUserId':getattr(ctx,'actor_user_id',ctx.user_id)}},ctx.user_id,ident=data['operationId'])
    from ..workshops.models import WarehouseCollaboration
    WarehouseCollaboration.objects.get_or_create(task=task,kind='production_receipt' if task.production_line_id else 'finished_receipt',defaults={'ledger_id':task.ledger_id,'quantity':task.quantity,'created_by_user_id':ctx.user_id})
    return {'id':str(delivery.pk),'status':'pending_send','quantity':str(task.quantity),'syncMessage':'已提交仓储协作，等待仓储确认'}
