"""Production draft demand and coverage for already issued historical batches.

Automatic configuration, batch creation and release evaluation are removed.
Coverage remains part of the historical execution/material protocol.
"""
from decimal import Decimal, ROUND_UP, localcontext
from django.db.models import Q
from django.utils import timezone
from ..shared.errors import require
from ..shared.services import touch
from ..bom.disposition_services import disposition_source
from ..production.models import ProductionLine
from ..purchases.models import PurchaseAllocation
from ..purchases.source_quantities import assigned
from ..workshops.issue_materials import held_capacity
from ..warehouse_sync.reservations.models import WarehouseReservationOwner

ZERO, STEP = Decimal(0), Decimal('.000001')


def production_requirements(run):
    """Derive confirmed make demand before a separate production registration exists.

    The product BOM wrapper belongs to final assembly. Bought/outsourced whole
    branches and already issued local work must never generate new child work.
    Existing execution quantities remain frozen; new work uses net whole-part
    coverage and propagates that quantity to its children.
    """
    from ..bom.supply_rules import outsourcing_state, arranged_quantity, BUY
    lines=list(run.lines.select_related('item').order_by('line_no'))
    by_id={x.pk:x for x in lines}
    existing={disposition_source(p.order.disposition.bom_run_line):p for p in
        ProductionLine.objects.filter(order__task=run.task_product.task,
            order__disposition__bom_run_line__run__task_product=run.task_product,
            order__disposition__bom_run_line__run__split_key=run.split_key).exclude(order__status='cancelled')
        .select_related('order__disposition__bom_run_line__run')}
    states,_=outsourcing_state(run)
    quantities,blocked,visiting={},{},set()
    wrappers={x.pk for x in lines if not x.parent_line_id and x.item_id==run.task_product.item_id
        and any(c.parent_line_id==x.pk for c in lines) and disposition_source(x) not in existing}
    def calculate(line):
        if line.pk in quantities:return quantities[line.pk]
        require(line.pk not in visiting,'BOM 存在循环父子关系',code='BOM_INVALID',status=409)
        visiting.add(line.pk)
        parent=by_id.get(line.parent_line_id)
        demand=(calculate(parent)*line.quantity/parent.quantity if parent and parent.quantity else line.quantity)
        key=disposition_source(line);actual=existing.get(key)
        local=actual and actual.order.progress_authority=='local' and actual.order.status!='draft'
        blocked[line.pk]=bool((parent and blocked[parent.pk]) or line.source_type in BUY or line.source_type=='outsource' or local)
        if blocked[line.pk]:amount=ZERO
        elif actual:amount=actual.quantity
        elif line.source_type=='make' and line.pk not in wrappers:
            state=states.get(key,{})
            covered=arranged_quantity({k:v for k,v in state.get('actions',{}).items()
                if k in {'reserve','purchase','outsource','transfer'}},state,demand=demand)
            amount=max(ZERO,demand-covered)
        else:amount=demand
        quantities[line.pk]=amount.quantize(STEP,rounding=ROUND_UP);visiting.remove(line.pk)
        return quantities[line.pk]
    with localcontext() as context:
        context.prec=64
        result=[]
        for line in lines:
            amount=calculate(line)
            if line.source_type=='make' and line.pk not in wrappers and amount>0:
                result.append((line,amount,existing.get(disposition_source(line))))
        return result


def ensure_production_demands(ctx,run):
    from ..bom.models import MaterialDisposition
    from ..bom.execution_services import update_execution
    for line,amount,actual in production_requirements(run):
        if actual:continue
        disposition,created=MaterialDisposition.objects.get_or_create(source_key=disposition_source(line),action='production',defaults={
            'ledger_id':run.ledger_id,'bom_run_line':line,'quantity':amount,
            'confirmed_at':timezone.now(),'created_by_user_id':ctx.user_id})
        if not created:
            disposition.bom_run_line=line;disposition.quantity=amount;disposition.confirmed_at=timezone.now();touch(disposition,ctx)
        update_execution(ctx,disposition,line)


def historical_binding(row, run):
    """Keep issued material identities frozen after equivalent recalculation."""
    if row.run_id == run.pk or not row.batches.exclude(status='cancelled').exists():
        return run
    require(row.run.source_signature == run.source_signature and row.run.product_quantity == run.product_quantity,
            'BOM 已变化，已下达批次须遵守原撤销规则', code='RELEASE_BOM_LOCKED', status=409)
    before = {disposition_source(x): x for x in row.run.lines.all()}
    after = {str(x.pk): before.get(disposition_source(x)) for x in run.lines.all()}
    require(len(before) == len(after) and all(after.values()) and len({x.pk for x in after.values()}) == len(after),
            'BOM 结构已改变，请先核对未开工批次', code='RELEASE_BOM_LOCKED', status=409)
    return row.run


def coverage(intent,line, *, subtract_committed=True):
    """Dated supply lots; arrived purchase quantity never counts again as future stock."""
    owners=WarehouseReservationOwner.objects.filter(product=intent.product,split_key=intent.split_key,owner_key='bom:'+disposition_source(line))
    owner=owners.first()
    held=held_capacity(owner,line,intent.run.source_signature,include_committed=True) if owner and owner.remote_id and owner.remote_version>0 else ZERO
    if owner:
        # Existing local executions are outside the new integration allowance.
        legacy=sum((p.material_quantity for p in owner.feeding_plans.exclude(task_lines__task__external_execution__isnull=False).distinct()),ZERO)
        held=max(ZERO,held-legacy)
    lots=[{'date':timezone.localdate().isoformat(),'quantity':held,'kind':'stock','id':str(owner.pk) if owner else ''}]
    allocations=PurchaseAllocation.objects.filter(task_product=intent.product,allocation_kind='task',order__status='ordered',
        order__ordered_contract__isnull=False,order__ordered_at__isnull=False).filter(
        Q(disposition__source_key=disposition_source(line))|Q(pre_purchase__disposition__source_key=disposition_source(line))).select_related('order_line__order','pre_purchase').prefetch_related(
            'order_line__followups','order_line__allocations','order_line__warehouse_feedbacks','order_line__returns')
    for allocation in allocations:
        if allocation.pre_purchase_id and (allocation.pre_purchase.status!='active' or allocation.pre_purchase.split_key!=intent.split_key):continue
        purchase=allocation.order_line
        followup=sorted(purchase.followups.all(),key=lambda x:(x.created_at,str(x.pk)),reverse=True)
        eta=next((x.expected_arrival_date for x in followup if x.expected_arrival_date),None) or purchase.required_date or purchase.order.required_date
        if not eta:continue
        received=assigned(purchase).get(allocation.pk,ZERO)
        returned=sum((x.quantity for x in purchase.returns.all() if x.status!='cancelled'),ZERO)
        # Conservatively reserve returned quantity until replacement is separately ordered.
        effective=max(ZERO,allocation.quantity-received-min(allocation.quantity,returned))
        if effective:lots.append({'date':eta.isoformat(),'quantity':effective,'kind':'purchase','id':str(allocation.pk)})
    lots.sort(key=lambda x:(x['date'],x['kind']!='stock',x['id']))
    committed=ZERO
    if not subtract_committed:return lots
    for batch in intent.batches.exclude(status='cancelled'):
        for output in batch.payload['lines']:
            committed+=sum((Decimal(x['quantity']) for x in output.get('materials',[]) if x['runLineId']==str(line.pk)),ZERO)
    for lot in lots:
        used=min(committed,lot['quantity']);lot['quantity']-=used;committed-=used
    return lots


