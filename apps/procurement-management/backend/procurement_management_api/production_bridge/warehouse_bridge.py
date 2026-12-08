"""Read-only execution projections preserve the existing warehouse source protocol."""
from decimal import Decimal
from types import SimpleNamespace
from django.db import transaction
from ..shared.errors import require
from ..shared.services import touch
from ..shared.serializers import wire
from ..workshops.models import WorkshopTask, WarehouseCollaboration
from ..workshops.feeding_models import ProductionFeedingPlan, ProductionFeedingTaskLine, ProductionFeedingPublication
from ..workshops.material_readiness import readiness
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..bom.models import BomRunLine
from ..bom.disposition_services import disposition_source
from ..catalogs.models import Ledger
from .models import ProductionReleaseBatch, ProductionExternalExecution
from .delivery import receive

ACTOR=SimpleNamespace(user_id='service:production-scheduling',actor_user_id='service:production-scheduling',is_proxy=False)


def sync_feeding(batch):
    for output in batch.payload['lines']:
        for material in output.get('materials',[]):
            if Decimal(material['quantity'])<=0:continue
            line=BomRunLine.objects.get(pk=material['runLineId'])
            require(line.item_id,'领料材料缺少采购物料档案',code='MATERIAL_MAPPING_REQUIRED',status=409)
            owner=WarehouseReservationOwner.objects.filter(product=batch.intent.product,split_key=batch.intent.split_key,
                owner_key='bom:'+disposition_source(line),status='active').first()
            if not owner or not owner.facts.get('companyId'):continue
            from ..bom.reservation_basis import ReservationBasis
            if not ReservationBasis(batch.intent.run).matches(owner,line):continue
            task=WorkshopTask.objects.get(pk=material['taskId'])
            plan,_=ProductionFeedingPlan.objects.get_or_create(owner=owner,production_scope='external:'+str(batch.pk)+':'+str(material['feedingLineId']),workshop=task.workshop,defaults={
                'ledger_id':batch.ledger_id,'bom_line':line,'material_quantity':material['quantity'],'production_quantity':batch.quantity,
                'source_signature':owner.source_signature,'source_snapshot':{
                    'itemId':str(line.item_id),'code':material['item']['code'],'name':material['item']['name'],
                    'unit':material['item']['unit'],'specification':material['item'].get('model','')},'created_by_user_id':ACTOR.user_id})
            require(Decimal(plan.material_quantity)==Decimal(material['quantity']),'冻结领料计划已变化',status=409)
            ProductionFeedingTaskLine.objects.get_or_create(pk=material['feedingLineId'],defaults={
                'ledger_id':batch.ledger_id,'plan':plan,'task':task,'quantity':material['quantity'],'created_by_user_id':ACTOR.user_id})
            output_source=batch.source_line or batch.intent.product
            require(output_source.item_id,'生产对象缺少采购物料档案',code='MATERIAL_MAPPING_REQUIRED',status=409)
            publication,_=ProductionFeedingPublication.objects.get_or_create(task=task,defaults={
                'ledger_id':batch.ledger_id,'company_id':str(owner.facts['companyId']),
                'source_snapshot':{'itemId':str(output_source.item_id),'code':task.item_code,'name':task.item_name,
                    'unit':task.unit,'specification':output_source.model},'created_by_user_id':ACTOR.user_id})
            require(publication.company_id==str(owner.facts['companyId']),'同一任务的领料公司不一致',status=409)


def material_facts(batch):
    facts={}
    for relation in batch.executions.select_related('task__production_line__order','task__assembly_line__target'):
        task=relation.task
        required=[m for x in batch.payload['lines'] for m in x.get('materials',[]) if m['taskId']==str(task.pk) and Decimal(m['quantity'])>0]
        material=readiness(task) if required else {'required':False,'readyQuantity':str(task.quantity),'state':'not_required','reasons':[],'materials':[]}
        if required and task.feeding_lines.count()!=len(required):
            material={'required':True,'readyQuantity':'0','state':'unassigned','reasons':['尚未取得全部材料的有效预留及领料归属'],'materials':[]}
        if task.assembly_line_id:
            from ..tasks.preparation_materials import material_capacities
            target=task.assembly_line.target
            ready,_,_=material_capacities(target.task_product,target.split_key,target.required_quantity)
            # An explicitly manufactured product root must be handed over before
            # assembly; its raw inputs alone cannot also count as a finished kit.
            from ..production.models import ProductionLine
            from ..production.progress import quantities
            roots=ProductionLine.objects.filter(order__task=target.task_product.task,
                order__disposition__bom_run_line__run__task_product=target.task_product,
                order__disposition__bom_run_line__run__split_key=target.split_key,
                order__disposition__bom_run_line__parent_line__isnull=True,
                item_id=target.task_product.item_id).exclude(order__status='cancelled').select_related('order')
            if roots.exists():ready=min(ready,sum((quantities(row)[1] for row in roots),Decimal(0)))
            used=sum((t.completed_quantity for b in batch.intent.batches.exclude(status='cancelled').filter(assembly_target=target).exclude(pk=batch.pk)
                for t in WorkshopTask.objects.filter(external_batch_id=b.pk)),Decimal(0))
            kit=min(task.quantity,max(Decimal(0),ready-used))
            available=min(kit,Decimal(material['readyQuantity']))
            material={**material,'assemblyKitQuantity':str(ready),'required':True,'readyQuantity':str(available),
                'state':'ready' if available>=task.quantity else 'waiting','reasons':[] if available>=task.quantity else material['reasons']+['装配部件尚未齐备，须完成实领和前道交接']}
        # Current contract/follow-up dates update warnings without shifting schedules.
        etas=[]
        if task.assembly_line_id:
            from .planner import coverage
            complete=True
            for output in batch.payload['lines']:
                for material_input in output.get('materials',[]):
                    raw=BomRunLine.objects.get(pk=material_input['runLineId'])
                    lots=coverage(batch.intent,raw,subtract_committed=False)
                    needed=Decimal(material_input['quantity'])
                    for lot in lots:
                        if lot['quantity']>0:etas.append(lot['date']);needed-=lot['quantity']
                        if needed<=0:break
                    if needed>0:complete=False
            production_tasks=WorkshopTask.objects.filter(external_batch_id__in=batch.intent.batches.filter(source_line__isnull=False).exclude(status='cancelled').values('pk'))
            for predecessor in production_tasks:
                date=predecessor.plan_details.get('plannedEnd') or predecessor.plan_details.get('materialReadyDate')
                if date:etas.append(date)
                if predecessor.status!='handed_off' and not predecessor.plan_details.get('plannedEnd'):complete=False
            if not complete:etas=[]
        for output in batch.payload['lines']:
            for m in output.get('materials',[]):
                for claim in m['claims']:
                    if claim['kind']!='purchase':continue
                    from ..purchases.models import PurchaseAllocation
                    allocation=PurchaseAllocation.objects.select_related('order_line__order').filter(pk=claim['id']).first()
                    if not allocation or allocation.order_line.order.status!='ordered':
                        material={**material,'state':'blocked','required':True,'reasons':material['reasons']+['采购覆盖已失效，请核对原任务；已实领数量仍按真实事实计算']};continue
                    purchase=allocation.order_line
                    eta=purchase.followups.exclude(expected_arrival_date=None).order_by('-created_at','-id').values_list('expected_arrival_date',flat=True).first() or purchase.required_date or purchase.order.required_date
                    if eta:etas.append(eta.isoformat())
        facts[str(task.pk)]={**material,'materialReadyDate':max(etas) if etas else task.plan_details.get('materialReadyDate'),
            'sourceActive':batch.status not in ('cancelled','cancelling') and batch.intent.product.task.status not in ('cancelled','closed','archived'),
            'hasActualConsumption':any(Decimal(str(c.get('consumedQuantity','0')))>0 for owner in WarehouseReservationOwner.objects.filter(product=batch.intent.product,split_key=batch.intent.split_key) for c in owner.facts.get('productionConsumptions',[]) if c.get('taskId')==str(task.pk)),
            'version':str(task.row_version),'warehouseRequests':[{'id':str(r.pk),'kind':r.kind,'status':r.status,'quantity':str(r.quantity),'companyId':r.company_id,'syncError':r.sync_error,'warehouseSnapshot':r.warehouse_snapshot} for r in task.warehouse_requests.all()]}
    return facts


def refresh_materials(data):
    batch=ProductionReleaseBatch.objects.select_related('intent__product__task','intent__run').filter(pk=data['batchId']).first()
    require(batch,'批次不存在',status=404)
    # Read warehouse online before opening the local transaction. Never degrade to cached facts.
    from ..warehouse_sync.reservations.client import ReservationClient
    from ..warehouse_sync.reservations.worker import apply_facts
    from ..warehouse_sync.reservations.models import WarehouseReservationCommand,ACTIVE
    require(not WarehouseReservationCommand.objects.filter(task=batch.intent.product.task,status__in=ACTIVE).exists(),'仓储预留正在变更，暂不能核对实际领料',code='MATERIAL_FACTS_PENDING',status=409)
    require(not ProductionFeedingTaskLine.objects.filter(task__external_batch_id=batch.pk,quantity__gt=0,plan__owner__remote_id='').exists(),
        '尚未取得正式仓储预留身份',code='MATERIAL_FACTS_INCOMPLETE',status=503)
    owners=list(WarehouseReservationOwner.objects.filter(product=batch.intent.product,split_key=batch.intent.split_key).exclude(remote_id=''))
    if owners:
        companies={o.facts.get('companyId') for o in owners}
        require(None not in companies and len(companies)==1,'仓储公司归属不完整',status=409)
        current={str(f['id']):f for f in ReservationClient().facts(batch.ledger_id,next(iter(companies)),taskId=str(batch.intent.product.task_id))}
        require(all(o.remote_id in current for o in owners),'仓储未返回完整材料事实',code='MATERIAL_FACTS_INCOMPLETE',status=503)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        require(not WarehouseReservationCommand.objects.filter(task=batch.intent.product.task,status__in=ACTIVE).exists(),
            '仓储预留正在变更，暂不能核对实际领料',code='MATERIAL_FACTS_PENDING',status=409)
        latest=list(WarehouseReservationOwner.objects.filter(product=batch.intent.product,split_key=batch.intent.split_key).exclude(remote_id=''))
        require({o.pk for o in latest}=={o.pk for o in owners},'材料归属已变化，请重新核对',code='MATERIAL_FACTS_INCOMPLETE',status=503)
        for owner in latest:
            fact=current.get(owner.remote_id,{})
            require(int(fact.get('version',0))==owner.remote_version and int(fact.get('factRevision',0))>=int(owner.facts.get('factRevision',0)),
                '仓储材料事实版本尚未一致，请稍后重试',code='MATERIAL_FACTS_INCOMPLETE',status=503)
            apply_facts(owner.pk,fact)
        batch.refresh_from_db()
        sync_feeding(batch)
        revision=batch.progress_snapshot.get('materialRevision',0)+1
        batch.progress_snapshot={**batch.progress_snapshot,'materialRevision':revision};batch.save()
        return {'batchId':str(batch.pk),'revision':revision,'facts':material_facts(batch)}


def progress(data):
    from .inputs import Progress
    serializer=Progress(data=data);serializer.is_valid(raise_exception=True)
    data={**data, 'taskId':str(serializer.validated_data['taskId'])}
    batch=ProductionReleaseBatch.objects.select_related('intent__product__task','source_line__order').filter(pk=data['batchId']).first()
    require(batch,'批次不存在',status=404)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        def apply():
            relation=ProductionExternalExecution.objects.select_for_update().select_related('task').filter(batch=batch,task_id=data['taskId']).first()
            require(relation,'执行任务不属于此批次',status=404)
            task=relation.task
            if data['revision'] <= relation.progress_revision:return {'taskId':str(task.pk),'revision':relation.progress_revision,'ignored':True}
            from .inputs import Progress
            from ..shared.views import validated
            values=Progress(data=data);values.is_valid(raise_exception=True);value=values.validated_data
            require(value['quantity']==task.quantity and value['handedQuantity']<=value['completedQuantity']<=task.quantity,'进度数量不合法',status=409)
            require(len(value['operationTotals'])==len(task.operations) and all(x<=task.quantity for x in value['operationTotals']), '工序累计数量无效',status=409)
            posted=sum((Decimal(r.warehouse_snapshot.get('facts',{}).get('postedQuantity','0')) for r in task.warehouse_requests.all()),Decimal(0))
            require(value['completedQuantity']>=posted,'返工不能冲销本批已合格入库数量',status=409)
            require(value['cycle'] in (task.cycle,task.cycle+1),'返工轮次无效',status=409)
            if value['cycle']==task.cycle:
                require(all(x>=Decimal(y) for x,y in zip(value['operationTotals'],task.operation_totals)) and value['handedQuantity']>=task.handed_quantity,'同轮进度不能倒退',status=409)
            require(value['completedQuantity']==value['operationTotals'][-1] and all(a>=b for a,b in zip(value['operationTotals'],value['operationTotals'][1:])),'工序链累计进度不一致',status=409)
            task.completed_quantity,task.handed_quantity,task.status=value['completedQuantity'],value['handedQuantity'],value['status']
            task.operation_totals=[str(x) for x in value['operationTotals']];task.cycle=value['cycle']
            plan=value.get('plan',{})
            require(isinstance(plan,dict) and set(plan)<={'plannedStart','plannedEnd'},'进度计划字段无效')
            from datetime import date
            for day in plan.values():
                try:
                    if day is not None:date.fromisoformat(day)
                except (TypeError,ValueError):require(False,'计划日期无效')
            task.plan_details={**task.plan_details,**plan};touch(task,ACTOR)
            relation.progress_revision=value['revision'];relation.save()
            from ..audit.services import log
            log(ACTOR,task,'production_progress_received',{'actor':value['actor'],'revision':value['revision'],'cycle':value['cycle'],'operationId':data['operationId']})
            if batch.source_line:
                from ..production.progress import quantities
                line=batch.source_line;line.completed_quantity=quantities(line)[0];touch(line,ACTOR)
            return {'taskId':str(task.pk),'revision':relation.progress_revision}
        return receive('progress',data,apply)


def warehouse_command(data):
    from .inputs import WarehouseCommand
    serializer=WarehouseCommand(data=data);serializer.is_valid(raise_exception=True)
    data=wire(serializer.validated_data)
    batch=ProductionReleaseBatch.objects.filter(pk=data['batchId']).first()
    require(batch,'批次不存在',status=404)
    task=WorkshopTask.objects.filter(external_batch_id=batch.pk,pk=data['taskId']).first()
    require(task,'执行任务不存在',status=404)
    from ..workshops.warehouse import publication_item
    from ..warehouse_sync.reservations.bindings import read_binding
    binding=read_binding(batch.ledger_id)
    obj=publication_item(task);material=binding['materials'].get(str(obj.pk))
    require(material and material['unit']==task.unit,'生产物料未绑定仓储',status=409)
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=batch.ledger_id)
        task=WorkshopTask.objects.select_for_update().get(pk=task.pk)
        batch.refresh_from_db()
        def apply():
            require(batch.status=='accepted','批次正在撤销或未确认接收，不能发布仓储来源',status=409)
            require(not task.successors.exists() and task.status=='handed_off','仅末道完成交接后可申请入库',status=409)
            row,_=WarehouseCollaboration.objects.get_or_create(task=task,kind='production_receipt' if task.production_line_id else 'finished_receipt',defaults={
                'ledger_id':batch.ledger_id,'quantity':task.quantity,'company_id':str(binding['companyId']),
                'source_snapshot':{'itemId':str(obj.pk),'code':obj.code,'name':obj.name,'unit':obj.unit,'specification':obj.model},'created_by_user_id':data['actor']['userId']})
            from ..audit.services import log
            log(SimpleNamespace(user_id=data['actor']['userId'],actor_user_id=data['actor'].get('actorUserId',data['actor']['userId']),is_proxy=data['actor'].get('actorUserId',data['actor']['userId'])!=data['actor']['userId']),row,'external_request_receipt')
            return {'id':str(row.pk),'status':row.status,'quantity':str(row.quantity),'warehouseSnapshot':row.warehouse_snapshot}
        return receive('warehouse-command',data,apply)
