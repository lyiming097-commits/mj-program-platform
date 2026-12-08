"""Two-phase receipt withdrawal; unknown delivery never releases source claims."""
from types import SimpleNamespace
from uuid import UUID, uuid5
from django.db import transaction
from django.utils import timezone
from ..catalogs.models import Ledger
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..production_bridge.delivery import enqueue
from ..production_bridge.transport import call
from ..production_bridge.models import ProductionBridgeDelivery
from ..production_bridge.cancellation import no_consumption
from ..production_bridge.warehouse_bridge import refresh_materials
from ..workshops.feeding_models import ProductionFeedingPublication
from .models import ProductionSheetDispatch
from .services import sheet_for
from ..access.permissions import require_task_writer

ACTOR=SimpleNamespace(user_id='service:production-bridge')


def command(ctx,kind,sheet,data,action):
    require_task_writer(ctx,sheet.task)
    outgoing=ProductionSheetDispatch.objects.select_for_update().select_related('delivery').filter(pk=data['dispatchId'],freeze__kind=kind,freeze__sheet_id=sheet.pk).first()
    require(outgoing,'下发记录不存在或不属于此单',status=404)
    check_version(outgoing,data['expectedVersion'])
    require(outgoing.status in ('pending','received','withdrawing'),'此下发已撤回',status=409)
    if action=='retry':
        delivery_id=outgoing.withdrawal.get('deliveryId') if outgoing.status=='withdrawing' else None
        delivery=ProductionBridgeDelivery.objects.select_for_update().get(pk=delivery_id or outgoing.delivery_id)
        require(delivery.status not in ('sent','rejected'),'此投递已结束，无需重试',status=409)
        # A leased delivery remains leased; the sender owns recovery after expiry.
        delivery.next_attempt_at=None
        delivery.save(update_fields=['next_attempt_at','updated_at'])
    else:
        require(outgoing.status!='withdrawing','撤回已提交，请等待两端核验',status=409)
        require(bool(data.get('reason','').strip()),'撤回原因必填')
        outgoing.withdrawal={'phase':'await-receipt','operationId':str(data['operationId']), 'reason':data['reason'],
            'actor':{'userId':ctx.user_id,'actorUserId':getattr(ctx,'actor_user_id',ctx.user_id)}}
        outgoing.status='withdrawing'
        touch(outgoing,ctx)
    return {'id':str(outgoing.pk),'version':str(outgoing.row_version),'status':outgoing.status}


def advance(ident):
    outgoing=ProductionSheetDispatch.objects.select_related('delivery').get(pk=ident)
    state=dict(outgoing.withdrawal)
    if state['phase']=='await-receipt':
        if outgoing.delivery.status!='sent':return
        remote=call('sheet-status',{'operationId':str(uuid5(UUID(state['operationId']),'status')),'dispatchId':str(ident)})
        with transaction.atomic():
            Ledger.objects.select_for_update().get(pk=outgoing.ledger_id)
            current=ProductionSheetDispatch.objects.select_for_update().get(pk=ident)
            if current.withdrawal!=state:return
            delivery=enqueue('sheet-withdraw-prepare',{'dispatchId':str(ident),'expectedState':remote,
                'reason':state['reason'],'actor':state['actor']},ident=uuid5(UUID(state['operationId']),'prepare'))
            state.update(phase='freeze',deliveryId=str(delivery.pk))
            current.withdrawal=state;touch(current,ACTOR)
        return
    delivery=ProductionBridgeDelivery.objects.get(pk=state['deliveryId'])
    if delivery.status=='rejected' and state['phase']=='freeze':
        with transaction.atomic():
            Ledger.objects.select_for_update().get(pk=outgoing.ledger_id)
            current=ProductionSheetDispatch.objects.select_for_update().get(pk=ident)
            if current.withdrawal!=state:return
            current.status='received';current.withdrawal={**state,'phase':'rejected','error':delivery.error};touch(current,ACTOR)
        return
    if delivery.status!='sent':return
    batches=[c.batch for c in outgoing.claims.select_related('batch') if c.batch_id]
    if state['phase']=='warehouse':
        if ProductionFeedingPublication.objects.filter(task__external_batch_id__in=[b.pk for b in batches]).exclude(status='ready').exists():return
        for batch in batches:
            facts=refresh_materials({'operationId':str(uuid5(batch.pk,'sheet-withdraw-materials')),'batchId':str(batch.pk)})
            require(no_consumption(facts['facts']),'仓储存在实领或入库事实，撤回保持冻结，请核对',code='EXECUTION_LOCKED',status=409)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=outgoing.ledger_id)
        current=ProductionSheetDispatch.objects.select_for_update().get(pk=ident)
        if current.withdrawal!=state:return
        if state['phase']=='freeze':
            for batch in batches:
                batch.status='cancelling';touch(batch,ACTOR)
            for publication in ProductionFeedingPublication.objects.filter(task__external_batch_id__in=[b.pk for b in batches]):
                publication.status='pending';touch(publication,ACTOR)
            state['phase']='warehouse'
        elif state['phase']=='warehouse':
            final=enqueue('sheet-withdraw-finalize',{'dispatchId':str(ident),'materialProof':True,
                'prepareOperationId':str(uuid5(UUID(state['operationId']),'prepare'))},ident=uuid5(UUID(state['operationId']),'finalize'))
            state.update(phase='finalize',deliveryId=str(final.pk))
        elif state['phase']=='finalize':
            require(delivery.result.get('status')=='withdrawn','生产端撤回尚未确认',status=502)
            for batch in batches:
                batch.status='cancelled';touch(batch,ACTOR)
                from ..workshops.models import WorkshopTask
                for task in WorkshopTask.objects.filter(external_batch_id=batch.pk):
                    task.status='cancelled';touch(task,ACTOR)
            current.claims.update(active=False)
            from ..production.models import ProductionOrder
            for order in ProductionOrder.objects.filter(lines__release_batches__pk__in=[b.pk for b in batches]).distinct():
                if not order.lines.filter(workshop_tasks__isnull=False).exclude(workshop_tasks__status='cancelled').exists():
                    order.status='draft';order.progress_authority='external';touch(order,ACTOR)
            current.status='withdrawn';state['phase']='complete'
        current.withdrawal=state;touch(current,ACTOR)


def tick(limit=20):
    import logging
    for ident in ProductionSheetDispatch.objects.filter(status='withdrawing').order_by('updated_at').values_list('pk',flat=True)[:limit]:
        try:
            advance(ident)
        except Exception as exc:
            logging.getLogger(__name__).warning('任务单撤回 %s 保留占用: %s',ident,exc)
            with transaction.atomic():
                obj=ProductionSheetDispatch.objects.select_for_update().get(pk=ident)
                obj.withdrawal={**obj.withdrawal,'error':str(exc)[:2000]};obj.save(update_fields=['withdrawal','updated_at'])
