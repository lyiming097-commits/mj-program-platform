"""Durable per-order forecast refresh. No warehouse I/O, no issue-evidence writes.

A generation is queued in the fact writer's transaction. Claiming commits a lease;
calculation locks the same policy/ledger boundary as business commands and checks
both token and generation before publishing all projections atomically.
"""
import logging
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from ..catalogs.models import Ledger
from ..bom.reservation_basis import ReservationBasis
from ..tasks.models import ProcurementTask
from ..production.models import ProductionLine
from ..purchases.material_policy import policy_transaction
from ..shared.services import signature
from .arrival_models import ProductionArrival, ProductionArrivalRefresh
from .feeding_models import ProductionFeedingPublication, ProductionFeedingTaskLine

ZERO = Decimal(0)
ACTOR = 'production-arrival-worker'
logger = logging.getLogger(__name__)


def enqueue(task_id):
    task = ProcurementTask.objects.filter(pk=task_id).only('pk', 'ledger_id').first()
    if not task:
        return
    # ON CONFLICT/get_or_create plus F keeps concurrent requests deduplicated.
    row, created = ProductionArrivalRefresh.objects.get_or_create(task_id=task_id,
        defaults={'ledger_id':task.ledger_id, 'created_by_user_id':ACTOR})
    if not created:
        ProductionArrivalRefresh.objects.filter(pk=row.pk).update(generation=F('generation')+1,
            retry_at=None, updated_at=timezone.now())


def publish_bound(task):
    """Pending demand is publishable only with unambiguous real owner identities."""
    from .contract_coverage import current_material
    rows = list(task.feeding_lines.filter(quantity__gt=0).select_related('plan__owner', 'plan__bom_line__run'))
    if not rows or task.status == 'cancelled':
        return
    companies = set()
    for row in rows:
        plan, owner = row.plan, row.plan.owner
        material = current_material(plan.bom_line)
        if not owner or not material or not ReservationBasis(material.run).matches(owner, material):
            return
        if owner.status != 'active' or owner.facts.get('cancelRequested') or owner.facts.get('frozenByCommandId'):
            return
        company = str(owner.facts.get('companyId') or '')
        if not company or (plan.company_id and company != plan.company_id):
            return
        companies.add(company)
    if len(companies) != 1:
        return
    company = next(iter(companies))
    for row in rows:
        if not row.plan.company_id:
            row.plan.company_id = company
            row.plan.save(update_fields=['company_id'])
    item = task.production_line.item if task.production_line_id else task.assembly_line.target.task_product.item
    if not item or not item.enabled:
        return
    publication, created = ProductionFeedingPublication.objects.get_or_create(task=task,
        defaults={'ledger_id':task.ledger_id, 'company_id':company, 'created_by_user_id':ACTOR,
            'source_snapshot':{'itemId':str(item.pk), 'code':item.code, 'name':item.name,
                'unit':item.unit, 'specification':item.model}})
    if not created and publication.company_id == company:
        ProductionFeedingPublication.objects.filter(pk=publication.pk).update(status='pending', error='',
            row_version=F('row_version')+1, updated_at=timezone.now())


def _source_key(source):
    return (source['kind'], source.get('allocationId') or source.get('ownerId'))


def _allocate(material, rows, previous):
    """A pool belongs to exactly one task/product/BOM path/material identity."""
    from .contract_coverage import contract_sources
    from .issue_materials import held_capacity
    from ..bom.disposition_services import disposition_source
    from ..warehouse_sync.reservations.models import WarehouseReservationOwner
    run = material.run
    owner = WarehouseReservationOwner.objects.filter(ledger_id=run.ledger_id, task_id=run.task_product.task_id,
        product_id=run.task_product_id, split_key=run.split_key, owner_key='bom:'+disposition_source(material)).first()
    raw = held_capacity(owner, material, run.source_signature, include_committed=True)
    facts = owner.facts if owner and isinstance(owner.facts, dict) else {}
    active_ids = {(str(row.task_id),str(row.pk)) for row in rows}
    consumed = {}
    spent = ZERO
    consumptions=facts.get('productionConsumptions', [])
    for fact in consumptions if isinstance(consumptions,list) and all(isinstance(f,dict) for f in consumptions) else []:
        key = (fact.get('taskId'), fact.get('feedingLineId'))
        amount = Decimal(fact.get('consumedQuantity', '0')) if raw else ZERO
        spent += amount
        if key in active_ids:
            consumed[key] = consumed.get(key,ZERO)+amount
    # Actual consumption is pinned to its original feeding line before residual
    # holds are distributed. A later batch can never borrow already spent stock.
    own = {row.pk:min(row.quantity,consumed.get((str(row.task_id),str(row.pk)),ZERO)) for row in rows}
    raw = max(ZERO,raw-spent)
    sources = [dict(source, kind='contract') for source in contract_sources(material, allow_internal=True)]
    stock = {'kind':'reservation','ownerId':str(owner.pk) if owner else '',
        'quantity':str(raw),'arrivalDate':None,'ownerVersion':str(owner.row_version) if owner else '',
        'factRevision':facts.get('factRevision'), 'sourceSignature':owner.source_signature if owner else '',
        'remoteVersion':str(owner.remote_version) if owner else ''}
    sources.insert(0,stock)
    by_source = {_source_key(source):source for source in sources}
    results = {row.pk:[] for row in rows}
    remaining = {row.pk:row.quantity-own[row.pk] for row in rows}
    for row in rows:
        if own[row.pk]:
            results[row.pk].append(dict(stock,quantity=str(own[row.pk]), consumed=True))
    def take(row, source, limit):
        if source['kind']=='reservation' and (row.plan.company_id and row.plan.company_id != str(facts.get('companyId') or '')):
            return
        quantity = min(remaining[row.pk],Decimal(source['quantity']),limit)
        if quantity > 0:
            results[row.pk].append(dict(source,quantity=str(quantity)))
            source['quantity']=str(Decimal(source['quantity'])-quantity)
            remaining[row.pk]-=quantity
    # Stock supersedes commercial promises, never adds a second fulfilment.
    # Preserve valid existing reservation ownership before allocating free holds.
    for row in rows:
        for old in previous.get(str(row.pk),[]):
            if old['kind']=='reservation' and not old.get('consumed'):
                take(row, stock, Decimal(old['quantity']))
    for row in rows:
        take(row,stock,remaining[row.pk])
    # Keep effective frozen allocations even if another contract now has an
    # earlier date. Only deficits enter the deterministic issue-time queue.
    for row in rows:
        for old in previous.get(str(row.pk),[]):
            source=by_source.get(_source_key(old))
            if source and source['kind']=='contract':
                take(row,source,Decimal(old['quantity']))
    for row in rows:
        for source in sources[1:]:
            take(row,source,remaining[row.pk])
    return results,remaining


def calculate(task_id):
    """Read local facts in worker only; callers hold policy and ledger locks."""
    from .contract_coverage import current_material
    from ..warehouse_sync.reservations.models import WarehouseReservationOwner
    # Bind pending identities only from current valid warehouse facts.
    from .contract_coverage import bind_pending
    for owner in WarehouseReservationOwner.objects.filter(task_id=task_id, status='active'):
        bind_pending(owner)
    lines = list(ProductionLine.objects.filter(order__task_id=task_id, order__progress_authority='local',
        order__external_revision__isnull=True).exclude(order__progress_snapshot__has_key='demandDeliveryId').exclude(order__status__in=['draft','cancelled','completed']).exclude(order__task__status__in=['cancelled','closed','archived'])
        .filter(completed_quantity__lt=F('quantity')).select_related('order'))
    if not lines:
        return []
    previous={}
    for projection in ProductionArrival.objects.filter(production_line__order__task_id=task_id):
        for row in projection.basis:
            previous[row['feedingLineId']]=row.get('allocations',[])
    rows=list(ProductionFeedingTaskLine.objects.filter(task__procurement_task_id=task_id).exclude(
        task__status='cancelled').select_related('task','plan__bom_line__run__task_product','plan__owner')
        .prefetch_related('issue_coverages').order_by('task__issued_at','task_id','id'))
    groups=defaultdict(list)
    current={}
    for row in rows:
        material=current_material(row.plan.bom_line)
        current[row.pk]=material
        if material:
            groups[material.pk].append(row)
        if str(row.pk) not in previous:
            previous[str(row.pk)]=[dict(e.snapshot,kind=e.source_kind,quantity=str(e.quantity),
                ownerId=str(e.reservation_owner_id) if e.reservation_owner_id else '',
                allocationId=str(e.allocation_id) if e.allocation_id else '')
                for e in row.issue_coverages.all() if e.revision==row.coverage_revision]
    allocated,shortages={},{}
    for group in groups.values():
        result,remaining=_allocate(current[group[0].pk],group,previous)
        allocated.update(result);shortages.update(remaining)
    result=[]
    for line in lines:
        details=[];reasons=[];dates=[];all_stock=True
        own_rows=[row for row in rows if row.task.production_line_id==line.pk and row.quantity>0]
        companies={str(row.plan.owner.facts.get('companyId')) for row in own_rows if row.plan.owner_id and row.plan.owner.status=='active' and row.plan.owner.facts.get('companyId')}
        if len(companies)>1:reasons.append('用料预留存在多个公司归属，待核对后绑定')
        for row in own_rows:
            sources=allocated.get(row.pk,[])
            material=current[row.pk]
            shortage=shortages.get(row.pk,row.quantity)
            if material is None:
                reasons.append(f'{row.plan.bom_line.item_name}：BOM 来源已变化或物料身份异常')
            if shortage:
                reasons.append(f'{row.plan.bom_line.item_name}：有效预留及已下单合同不足，待安排 {shortage} {row.plan.bom_line.unit}')
                all_stock=False
            for source in sources:
                if source['kind']=='contract':
                    all_stock=False
                    if source.get('arrivalDate'):
                        dates.append(source['arrivalDate'])
                    else:
                        reasons.append(f'{row.plan.bom_line.item_name}：已下单采购的预计到料日期待定')
            details.append({'feedingLineId':str(row.pk),'runLineId':str(row.plan.bom_line_id),
                'sourceKey':row.plan.source_key,'quantity':str(row.quantity),'itemName':row.plan.bom_line.item_name,
                'shortageQuantity':str(shortage),'allocations':sources})
        # Legacy incomplete assignment must never be interpreted as zero demand.
        from .issue_materials import availability
        expected=availability(line.order)
        expected_rows=[r for r in expected['materials'] if r['targetId']==str(line.pk)]
        expected_demand={r['runLineId']:Decimal(r['quantity']) for r in expected_rows}
        assigned_demand=defaultdict(lambda:ZERO)
        for row in own_rows:
            if current[row.pk]:assigned_demand[str(current[row.pk].pk)]+=row.quantity
            owner=row.plan.owner
            if owner and row.plan.company_id and row.plan.company_id!=str(owner.facts.get('companyId') or ''):
                reasons.append(f'{row.plan.bom_line.item_name}：预留公司与冻结用料公司冲突，待核对')
        if expected_demand!=dict(assigned_demand):
            reasons.append('历史任务的完整用料归属待核对')
        if not expected['canIssue']:
            reasons.extend(expected['reasons'])
        state='waiting' if reasons else ('ready' if all_stock else 'expected')
        arrival=max(dates) if state=='expected' and dates else None
        result.append((line,dict(state=state,arrival_date=arrival,reasons=list(dict.fromkeys(reasons)),basis=details,
            source_signature=signature({'state':state,'date':arrival,'reasons':reasons,'basis':details}))))
    return result


@transaction.atomic
def claim():
    now=timezone.now()
    row=ProductionArrivalRefresh.objects.select_for_update(skip_locked=True).filter(
        generation__gt=F('completed_generation')).filter(Q(lease_until__isnull=True)|Q(lease_until__lte=now)).filter(
        Q(retry_at__isnull=True)|Q(retry_at__lte=now)).order_by('updated_at','id').first()
    if not row:
        return None
    row.lease_token=uuid4();row.lease_until=now+timedelta(minutes=5);row.attempts+=1
    row.save(update_fields=['lease_token','lease_until','attempts'])
    return row


@policy_transaction
def refresh(job):
    Ledger.objects.select_for_update().get(pk=job.ledger_id)
    result=calculate(job.task_id)
    current=ProductionArrivalRefresh.objects.select_for_update().get(pk=job.pk)
    if current.lease_token!=job.lease_token:
        return False
    if current.generation!=job.generation:
        current.lease_token=None;current.lease_until=None
        current.save(update_fields=['lease_token','lease_until'])
        return False
    for line,values in result:
        projection,created=ProductionArrival.objects.get_or_create(production_line=line,
            defaults={'ledger_id':line.ledger_id,'created_by_user_id':ACTOR})
        if projection.source_signature!=values['source_signature']:
            for key,value in values.items():setattr(projection,key,value)
            projection.row_version+=1
        projection.generation=job.generation
        projection.save()
    current.completed_generation=job.generation;current.error='';current.retry_at=None
    current.lease_token=None;current.lease_until=None
    current.save()
    return True


def tick(limit=10):
    count=0
    for _ in range(limit):
        job=claim()
        if job is None:break
        try:
            count+=int(refresh(job))
        except Exception as error:
            ProductionArrivalRefresh.objects.filter(pk=job.pk,lease_token=job.lease_token).update(
                lease_token=None,lease_until=None,retry_at=timezone.now()+timedelta(seconds=30),error=str(error)[:2000])
            logger.exception('生产自动到料日期刷新失败 task=%s',job.task_id)
    return count


def read_many(production_ids):
    result={str(pk):{'automaticArrival':True,'arrivalState':'pending','arrivalDate':None,
        'arrivalReasons':['到料日期正在后台计算'], 'arrivalBasis':[], 'arrivalVersion':None,'arrivalUpdatedAt':None}
        for pk in ProductionLine.objects.filter(pk__in=production_ids,order__progress_authority='local',
            order__external_revision__isnull=True).exclude(order__progress_snapshot__has_key='demandDeliveryId').exclude(order__status__in=['draft','completed','cancelled'])
            .filter(completed_quantity__lt=F('quantity')).values_list('pk',flat=True)}
    for row in ProductionArrival.objects.filter(production_line_id__in=production_ids):
        result[str(row.production_line_id)]=serialize(row)
    return result


def serialize(row):
    return {'automaticArrival':True,'arrivalState':row.state,
            'arrivalDate':row.arrival_date.isoformat() if row.arrival_date else None,
            'arrivalReasons':row.reasons,'arrivalBasis':row.basis,'arrivalVersion':str(row.row_version),
            'arrivalUpdatedAt':row.updated_at.isoformat()}
