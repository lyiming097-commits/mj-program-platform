"""Import issued procurement documents into the single local production workspace."""
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext, ROUND_DOWN
from itertools import groupby
from types import SimpleNamespace
from uuid import UUID, uuid4
from django.db import transaction
from django.utils import timezone
from ..catalogs.models import Item
from ..tasks.models import ProductionSource, SourceProduct
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..production.models import ProductionOrder, ProductionLine
from ..assembly.models import AssemblyTarget, AssemblySheet, AssemblySheetLine
from ..workshops.models import Workshop, WorkshopResource, WorkshopTask, ProductionAllocation
from ..workshops.production_sheets.models import ProductionTaskSheet, ProductionTaskSheetLine, ProductionSheetExecution
from ..workshops.process_routes import resolve_route, freeze_steps
from ..workshops.aps.models import APSMutex
from ..shared.errors import require
from ..shared.services import signature, touch
from ..workspace import workspace_id
from .models import ProductionSourceBinding, ProductionSourceRevision, ProductionIncomingBatch, ProductionIntegratedExecution, ProductionIssueDefaults
from .delivery import receive


def quantity(value, *, positive=True):
    try:
        result = Decimal(str(value))
        valid = result.is_finite() and result >= 0 and result < Decimal('10000000000000000') and result.as_tuple().exponent >= -6
    except (InvalidOperation, TypeError, ValueError):
        valid = False
    require(valid and (not positive or result > 0), '数量须为最多六位小数的有效十进制字符串')
    return result


def item(data):
    require(data.get('code') and data.get('name') and data.get('unit'), '物料编码、名称和单位必填')
    from ..process_materials.sync import _state
    from ..process_materials.queries import catalog_issue
    _state()
    existing = Item.objects.filter(code=data['code'],unit=data['unit']).first()
    reason = catalog_issue(existing, data['code'])
    require(not reason, reason, code='PROCESS_MATERIAL_REVIEW_REQUIRED', status=409)
    obj, _ = Item.objects.get_or_create(code=data['code'],unit=data['unit'], defaults={
        'name':data['name'], 'model':data.get('model',''), 'kind':'semi_finished',
        'default_supply':data.get('supply','make'), 'origin':'procurement', 'created_by_user_id':'service:procurement-management'})
    require(obj.enabled, '物料已在生产排程停用', code='SOURCE_ITEM_DISABLED', status=409)
    return obj


def source_context(data):
    require(data.get('sourceApp') == 'procurement-management', '任务来源应用无效')
    payload = data['payload']
    require(signature(payload) == data['sourceSignature'], '来源内容签名不一致', status=409)
    ledger = workspace_id()
    binding = ProductionSourceBinding.objects.filter(external_id=data['externalId']).first()
    if binding:
        require(data['sourceRevision'] >= binding.revision, '来源版本已过期', code='SOURCE_REVISION_STALE', status=409)
        require(data['sourceRevision'] != binding.revision or data['sourceSignature'] == binding.signature,
            '相同来源版本的内容不一致', code='SOURCE_REVISION_CONFLICT', status=409)
    else:
        source = ProductionSource.objects.create(ledger_id=ledger, number=payload['orderNumber'][:48]+'@'+signature(data['externalId'])[:24],
            title=payload['orderNumber'], status='running', received_at=timezone.now(), created_by_user_id=payload['compilerUserId'])
        product_item = item(payload['product'])
        product = SourceProduct.objects.create(ledger_id=ledger, task=source, line_no=1,item=product_item,
            item_code=product_item.code,item_name=payload['product']['name'],model=product_item.model,unit=product_item.unit,
            quantity=quantity(payload['product']['quantity']),supply='make',source_signature=data['sourceSignature'],
            required_date=payload['productDueDate'], created_by_user_id=payload['compilerUserId'])
        binding = ProductionSourceBinding(external_id=data['externalId'],product=product,
            revision=data['sourceRevision'],signature=data['sourceSignature'],payload=payload,created_by_user_id=payload['compilerUserId'])
    if binding.pk and binding.batches.exists():
        require(payload['product']['code'] == binding.payload['product']['code'] and payload['product']['unit'] == binding.payload['product']['unit'],
            '已下达产品不能更换物料或单位', code='SOURCE_EXECUTION_LOCKED', status=409)
        outputs={x['sourceLineId']:x for x in payload['outputs']}
        old_outputs={x['sourceLineId']:x for x in binding.payload['outputs']}
        committed={}
        for batch in binding.batches.exclude(status='cancelled'):
            for line in batch.payload['lines']:
                key=line['sourceLineId'];committed[key]=committed.get(key,Decimal(0))+quantity(line['quantity'])
        for key,amount in committed.items():
            current,old=outputs.get(key),old_outputs[key]
            require(current and quantity(current['quantity'])>=amount and current['item']==old['item'] and current['inputs']==old['inputs'],
                '已有下达批次，不能移除需求、减少已下达数量或覆盖冻结用料',code='SOURCE_EXECUTION_LOCKED',status=409)
    binding.revision, binding.signature, binding.payload = data['sourceRevision'], data['sourceSignature'], payload
    binding.save()
    historical, _ = ProductionSourceRevision.objects.get_or_create(binding=binding,revision=binding.revision,
        defaults={'signature':binding.signature,'payload':payload,'created_by_user_id':payload['compilerUserId']})
    require(historical.signature==binding.signature,'来源历史版本内容不一致',code='SOURCE_REVISION_CONFLICT',status=409)
    SourceProduct.objects.filter(pk=binding.product_id).update(required_date=payload['productDueDate'])
    from ..workshops.process_catalog import definitions
    catalog = definitions()
    routes = []
    for output in payload['outputs']:
        obj = item(output['item'])
        route = resolve_route(obj,obj.unit,{},assembly_only=output['kind']=='assembly',catalog=catalog)
        rules = {(r.material_code,r.material_unit):r.route_position for r in obj.process_route.feeding_rules.all()} if hasattr(obj,'process_route') else {}
        route.update(sourceLineId=output['sourceLineId'],kind=output['kind'],feeding=[{
            'runLineId':row['runLineId'], 'code':row['item']['code'], 'name':row['item']['name'],'unit':row['item']['unit'],
            'routePosition':0 if output['kind']=='assembly' else rules.get((row['item']['code'],row['item']['unit']))} for row in output['inputs']])
        route['itemName']=output['item']['name']
        routes.append(route)
    conditions=dict(historical.route_conditions)
    for route in routes:
        if route['canIssue']:
            conditions[signature([route['sourceLineId'],route['routeVersion'],route['steps']])]=route
    historical.route_conditions=conditions;historical.save(update_fields=['route_conditions'])
    defaults = {}
    for row in ProductionIssueDefaults.objects.select_related('workshop','group'):
        defaults[row.workshop.code] = {'leaderUserId':row.leader_user_id,'leaderName':row.leader_name,
            'groupId':str(row.group_id) if row.group_id else None,'groupEnabled':bool(row.group and row.group.enabled)}
    return {'externalId':binding.external_id,'sourceRevision':binding.revision,'routes':routes,'defaults':defaults,
        'routeSignature':signature(routes),'assemblyGroups':[{'id':str(g.pk),'name':g.name} for g in WorkshopResource.objects.filter(workshop__ledger_id=ledger,workshop__code='assembly',enabled=True)]}


def accept_batch(data, *, planning_workshop=None):
    binding = ProductionSourceBinding.objects.select_related('product__task').filter(external_id=data['externalId']).first()
    require(binding,'来源尚未同步',code='SOURCE_REVISION_CONFLICT',status=409)
    historical=binding.revisions.filter(revision=data['sourceRevision'],signature=data['sourceSignature']).first()
    require(historical,'下达来源版本尚未核验，请重新核对',code='SOURCE_REVISION_CONFLICT',status=409)
    payload, source = data['payload'], historical.payload
    # Only the authenticated local preparation command may create an unconfigured
    # planning task. The internal delivery API must still verify a frozen route.
    require(bool(payload.get('planningOnly')) == bool(planning_workshop),
            '待配置任务只能通过生产端来单准备入口生成', status=409)
    ident = UUID(payload['batchId'])
    old = ProductionIncomingBatch.objects.filter(pk=ident).first()
    if old:
        require(old.payload == payload,'批次已使用，不能覆盖已下达内容',code='BATCH_CONFLICT',status=409)
        return {'batchId':str(old.pk),'taskIds':[str(x) for x in old.executions.values_list('task_id',flat=True)]}
    require(payload.get('lines'), '下达批次没有明细')
    require(len({x['sourceLineId'] for x in payload['lines']})==len(payload['lines']),'同批来源明细重复')
    execution_ids=[x['id'] for line in payload['lines'] for x in line['executions']]
    require(len(set(execution_ids))==len(execution_ids),'执行任务编号重复')
    local_ledger, ctx = binding.product.ledger_id, SimpleNamespace(user_id=source['compilerUserId'])
    products = {row['sourceLineId']:row for row in source['outputs']}
    batch = ProductionIncomingBatch.objects.create(id=ident,binding=binding,payload=payload,created_by_user_id=ctx.user_id)
    from ..workshops.foundation import require_workshops
    workshops = require_workshops()
    sheets, ids = {}, []
    run = BomRun.objects.create(ledger_id=local_ledger, task_product=binding.product,run_no=binding.product.bom_runs.count()+1,
        source_signature=data['sourceSignature'],product_quantity=binding.product.quantity,confirmed_at=timezone.now(),created_by_user_id=ctx.user_id)
    for index, line in enumerate(payload['lines'],1):
        original = products.get(line['sourceLineId'])
        require(original and original['kind']==line['kind'], '明细不属于已确认来源')
        amount, output = quantity(line['quantity']), item(original['item'])
        already = sum((quantity(x['quantity']) for b in binding.batches.exclude(status='cancelled').exclude(pk=ident)
            for x in b.payload['lines'] if x['sourceLineId']==line['sourceLineId']), Decimal(0))
        require(already+amount <= quantity(original['quantity']), '累计下达超过确认需求',code='RELEASE_QUANTITY_EXCEEDED',status=409)
        expected={x['runLineId']:x for x in original['inputs']}
        require(len(line['materials'])==len(expected) and {x['runLineId'] for x in line['materials']}==set(expected),
            '下达用料须完整对应冻结来源',code='RELEASE_MATERIAL_MISMATCH',status=409)
        if planning_workshop:
            require(line['materials'] == original['inputs'], '待配置任务须保留全部冻结用料', status=409)
        else:
            require(len({x['feedingLineId'] for x in line['materials']})==len(line['materials']),'领料身份重复')
        for material in ([] if planning_workshop else line['materials']):
            source_input=expected[material['runLineId']]
            require(material['item']==source_input['item'],'下达物料与冻结来源不一致',code='RELEASE_MATERIAL_MISMATCH',status=409)
            require(any(x['id']==material['taskId'] and material['routePosition'] in x['positions'] for x in line['executions']),
                '领料归属不属于当前执行工序段',code='RELEASE_MATERIAL_MISMATCH',status=409)
            previous=sum((quantity(m['quantity'],positive=False) for b in binding.batches.exclude(status='cancelled').exclude(pk=ident)
                for x in b.payload['lines'] if x['sourceLineId']==line['sourceLineId']
                for m in x.get('materials',[]) if m['runLineId']==material['runLineId']),Decimal(0))
            with localcontext() as precision:
                precision.prec=64
                required=(quantity(source_input['quantity'])*(already+amount)/quantity(original['quantity'])).quantize(Decimal('.000001'),rounding=ROUND_DOWN)-previous
            require(quantity(material['quantity'],positive=False)==required,'下达用料数量与冻结需求或累计尾差不一致',
                code='RELEASE_MATERIAL_MISMATCH',status=409)
        route = line['route']
        # Queued batches retain a route version actually returned by this service.
        # A later configuration edit never mutates or invalidates that frozen delivery.
        frozen=historical.route_conditions.get(signature([line['sourceLineId'],route['routeVersion'],route['steps']]))
        require(planning_workshop or frozen and frozen['canIssue'],'冻结工艺尚未由生产排程核验',code='PROCESS_SOURCE_CHANGED',status=409)
        due = date.fromisoformat(source['productDueDate'])
        if line['kind']=='production':
            bom = BomRunLine.objects.create(ledger_id=local_ledger, run=run,line_no=index,item=output,item_code=output.code,
                item_name=output.name,unit=output.unit,quantity=amount,source_type='make',suggested_action='production',created_by_user_id=ctx.user_id)
            disposition = MaterialDisposition.objects.create(ledger_id=local_ledger,bom_run_line=bom,source_key=str(ident)+':'+str(index),action='production',quantity=amount,created_by_user_id=ctx.user_id)
            order = ProductionOrder.objects.create(ledger_id=local_ledger,task=binding.product.task,disposition=disposition,
                number=line.get('executionNumber',line['productionNumber']),required_date=due,status='issued',progress_authority='local',created_by_user_id=ctx.user_id)
            production = ProductionLine.objects.create(ledger_id=local_ledger,order=order,item=output,item_code=output.code,item_name=output.name,
                model=output.model,unit=output.unit,quantity=amount,created_by_user_id=ctx.user_id)
            assembly = None
        else:
            target,_ = AssemblyTarget.objects.get_or_create(task_product=binding.product,split_key=source.get('splitKey',''),defaults={
                'ledger_id':local_ledger,'name':output.name,'item_code':output.code,'unit':output.unit,'required_quantity':quantity(original['quantity']),
                'source_snapshot':source['product'],'created_by_user_id':ctx.user_id})
            production = None
        predecessor = None
        segments = [(code,list(steps)) for code,steps in groupby(route['steps'],key=lambda x:x['workshopCode'])]
        if planning_workshop:
            require(not route['steps'], '待配置任务不能携带未确认工艺')
            segments = [(planning_workshop, [])]
        require(len(segments)==len(line['executions']), '执行工序段与冻结路线不一致')
        for segment, ((code,steps), execution) in enumerate(zip(segments,line['executions'])):
            require(execution['workshop']==code and execution['segment']==segment and execution['positions']==[s['routePosition'] for s in steps], '执行工序段身份与冻结路线不一致')
            require(code in workshops, '车间不存在', status=409)
            workshop = workshops[code]
            header = payload['sheets'][code]
            require(header['leaderUserId'] and header['leaderName'], '缺少车间组长')
            sheet = sheets.get(code)
            if not sheet:
                common = dict(ledger_id=local_ledger,task=binding.product.task,number=header['number'],document_date=payload['documentDate'],
                    contract_name=source['contractName'],order_number=source['orderNumber'],leader_user_id=header['leaderUserId'],leader_name=header['leaderName'],
                    compiler_user_id=source['compilerUserId'],compiler_name=source['compilerName'],task_type=source['taskType'],purposes=source['purposes'],issued_at=timezone.now(),created_by_user_id=ctx.user_id)
                if line['kind']=='assembly':
                    group = WorkshopResource.objects.filter(pk=header['groupId'],workshop=workshop,enabled=True).first() if header.get('groupId') else None
                    require(planning_workshop or group,'请选择有效装配小组',code='ASSEMBLY_GROUP_REQUIRED',status=409)
                    sheet=AssemblySheet.objects.create(**common,group=group,status='issued',issued_by_user_id=ctx.user_id)
                else:
                    sheet=ProductionTaskSheet.objects.create(**common,workshop=workshop)
                sheets[code]=sheet
            if line['kind']=='assembly':
                assembly=AssemblySheetLine.objects.create(ledger_id=local_ledger,sheet=sheet,target=target,quantity=amount,due_date=due,
                    production_number=line['productionNumber'],arrival_date=line.get('materialReadyDate'),specification_snapshot=original['item'],created_by_user_id=ctx.user_id)
            seq=workshop.tasks.order_by('-sequence').values_list('sequence',flat=True).first() or 0
            task=WorkshopTask.objects.create(id=execution['id'],ledger_id=local_ledger,workshop=workshop,procurement_task=binding.product.task,
                production_line=production,assembly_line=assembly,predecessor=predecessor,item_code=output.code,item_name=output.name,unit=output.unit,
                quantity=amount,scheduling_mode='operation',route_segment=segment,required_date=due,issued_at=timezone.now(),sequence=seq+1,
                plan_details={'materialReadyDate':line.get('materialReadyDate'),'integrationBatchId':str(ident),
                    **({'preparationPending': True} if planning_workshop else {})},created_by_user_id=ctx.user_id)
            if not planning_workshop:
                freeze_steps(ctx,task,route,steps)
            ProductionIntegratedExecution.objects.create(batch=batch,task=task,created_by_user_id=ctx.user_id)
            ProductionAllocation.objects.create(ledger_id=local_ledger,workshop_task=task,task_product=binding.product,quantity=amount,created_by_user_id=ctx.user_id)
            if production:
                document_line,_=ProductionTaskSheetLine.objects.get_or_create(sheet=sheet,production_line=production,defaults={
                    'ledger_id':local_ledger,'line_no':sheet.lines.count()+1,'item':output,'item_code':output.code,'item_name':output.name,'model':output.model,'unit':output.unit,
                    'quantity':amount,'production_number':line['productionNumber'],'due_date':due,'arrival_date':line.get('materialReadyDate'),
                    'level_path':original.get('levelPath',''),'created_by_user_id':ctx.user_id})
                ProductionSheetExecution.objects.create(line=document_line,task=task)
            predecessor=task; ids.append(str(task.pk))
    from ..master_tasks.ingress import link_batch
    link_batch(batch)
    return {'batchId':str(batch.pk),'taskIds':ids,'sheets':[{'kind':'assembly' if isinstance(s,AssemblySheet) else 'production','id':str(s.pk),'number':s.number} for s in sheets.values()]}


def apply_materials(data):
    batch=ProductionIncomingBatch.objects.select_for_update().filter(pk=data['batchId']).first()
    require(batch,'下达批次不存在',status=404)
    if data['revision'] < batch.material_revision:return {'batchId':str(batch.pk),'revision':batch.material_revision,'ignored':True}
    if data['revision']==batch.material_revision:
        require(data['facts']==batch.material_facts,'相同材料版本内容不一致',status=409)
    ids=set(str(x) for x in batch.executions.values_list('task_id',flat=True))
    require(set(data['facts'])==ids,'材料事实须完整覆盖当前批次')
    for ident,fact in data['facts'].items():
        quantity(fact['readyQuantity'],positive=False)
        task=WorkshopTask.objects.get(pk=ident)
        require(quantity(fact['readyQuantity'],positive=False)<=task.quantity,'材料可办理数量超过任务数量')
        from ..workshops.models import WarehouseCollaboration
        from ..production.models import ProductionLine
        for row in fact.get('warehouseRequests',[]):
            require(row['kind'] in ('production_receipt','finished_receipt'),'仓储协作类型无效')
            request,_=WarehouseCollaboration.objects.get_or_create(task=task,kind=row['kind'],defaults={'ledger_id':task.ledger_id,'quantity':task.quantity,'created_by_user_id':'service:procurement-management'})
            request.status=row['status'];request.company_id=row['companyId'];request.sync_error=row['syncError'];request.warehouse_snapshot=row['warehouseSnapshot'];request.save()
            if task.production_line_id and not task.successors.exists():
                posted=quantity(row['warehouseSnapshot'].get('facts',{}).get('postedQuantity','0'),positive=False)
                require(posted<=task.handed_quantity,'仓储入库超过已交接数量')
                ProductionLine.objects.filter(pk=task.production_line_id).update(qualified_quantity=posted)
        task.plan_details={**task.plan_details,'materialReadyDate':fact.get('materialReadyDate'),'integrationMaterial':fact}
        WorkshopTask.objects.filter(pk=task.pk).update(plan_details=task.plan_details)
        if task.production_line_id:
            task.production_sheet_execution.line.__class__.objects.filter(pk=task.production_sheet_execution.line_id).update(arrival_date=fact.get('materialReadyDate'))
        else:
            AssemblySheetLine.objects.filter(pk=task.assembly_line_id).update(arrival_date=fact.get('materialReadyDate'))
    batch.material_revision,batch.material_facts=data['revision'],data['facts'];batch.save()
    from ..master_tasks.worker import mark_tasks
    mark_tasks(data['facts'])
    return {'batchId':str(batch.pk),'revision':batch.material_revision}


def dispatch(action,data):
    from .contracts import validate
    validate(action,data)
    with transaction.atomic():
        APSMutex.objects.select_for_update().get(key='shared')
        from ..catalogs.models import Ledger
        Ledger.objects.select_for_update().get(pk=workspace_id())
        from .source_withdrawal import inspect_source, withdraw_source, require_active
        if action in ('source-context','release-conditions','batches'):
            require_active(data['externalId'])
        if action=='source-status':
            return inspect_source(data)
        if action=='source-withdraw':
            return receive(action,data,lambda:withdraw_source(data))
        if action=='source-context':
            return receive(action,data,lambda:source_context(data))
        if action=='release-conditions':
            # A separate read refreshes route conditions without changing a replay result.
            return source_context(data)
        if action=='batches':
            return receive(action,data,lambda:accept_batch(data))
        if action=='materials':
            return receive(action,data,lambda:apply_materials(data))
        if action=='batch-status':
            from .cancellation import status
            return status(data)
        if action in ('cancel-prepare','cancel-finalize','cancel-abort'):
            from .cancellation import cancel
            return receive(action,data,lambda:cancel(action,data))
        require(False,'未知生产对接操作',status=404)
