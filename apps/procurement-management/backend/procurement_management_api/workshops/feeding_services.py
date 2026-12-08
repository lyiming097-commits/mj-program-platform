"""Explicit BOM-to-workshop ownership; deterministic cumulative batch proration."""
from decimal import Decimal, ROUND_DOWN
from django.db.models import Sum
from ..shared.errors import require
from ..shared.services import check_version, touch
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..bom.models import BomRun, BomRunLine
from ..bom.disposition_services import disposition_source
from ..bom.reservation_basis import ReservationBasis
from .feeding_models import ProductionFeedingPlan, ProductionFeedingTaskLine, ProductionFeedingPublication

ZERO = Decimal('0')
STEP = Decimal('.000001')


def _confirmed_run(product, split_key=''):
    # Recalculation drafts do not supersede the confirmed execution basis.
    from ..production.read_scope import read_once
    def read():
        run = BomRun.objects.filter(task_product=product, split_key=split_key,
            confirmed_at__isnull=False).defer('bom_source_snapshot').order_by('-run_no').first()
        if run is not None:
            run.task_product = product
        return run
    return read_once(('confirmed-run', product.pk, split_key), read)


def existing_plan(material, scope, workshop):
    # Keep cumulative proration when a new signed batch follows historical
    # stock-only batches. Their quantities and issue evidence stay unchanged.
    basis = ReservationBasis(material.run)
    return next((plan for plan in ProductionFeedingPlan.objects.filter(
        ledger_id=material.ledger_id, production_scope=scope, workshop=workshop,
        bom_line__run__task_product=material.run.task_product, bom_line__run__split_key=material.run.split_key
    ).select_related('bom_line__run', 'owner') if disposition_source(plan.bom_line) == disposition_source(material)
        and basis.equivalent(plan.bom_line, material)), None)


def candidates(product, split_key=''):
    run = _confirmed_run(product, split_key)
    if not run:
        return []
    owners = {row.owner_key:row for row in WarehouseReservationOwner.objects.filter(product=product,
        split_key=split_key, status='active', owner_key__startswith='bom:').prefetch_related('feeding_plans__workshop')}
    basis = ReservationBasis(run)
    rows = []
    from ..bom.material_requirements import planned_quantities
    demands = planned_quantities(run)
    for line in run.lines.select_related('item'):
        owner = owners.get('bom:' + disposition_source(line))
        if owner is None or not line.item_id or not basis.matches(owner, line):
            continue
        plans = owner.feeding_plans.all()
        allocated = sum((x.material_quantity for x in plans), ZERO)
        rows.append({'ownerId':str(owner.pk), 'runLineId':str(line.pk), 'sourceSignature':owner.source_signature,
            'productId':str(product.pk), 'productName':product.item_name, 'splitKey':split_key,
            'path':line.source_level_path, 'itemName':line.item_name, 'itemCode':line.item_code, 'unit':line.unit,
            'demandQuantity':str(demands[line.pk]), 'reservedQuantity':owner.facts.get('reservedQuantity', '0'),
            'allocatedQuantity':str(allocated), 'availableQuantity':str(max(ZERO, demands[line.pk]-allocated-Decimal(owner.facts.get('legacyConsumedQuantity', owner.facts.get('consumedQuantity','0'))))),
            'plans':[{'scope':x.production_scope, 'workshopCode':x.workshop.code, 'totalQuantity':str(x.material_quantity)} for x in plans]})
    return rows


def source_for(task):
    if task.assembly_line_id:
        target = task.assembly_line.target
        return target.task_product, target.split_key, 'assembly:' + str(target.pk), None
    line = task.production_line
    run = line.order.disposition.bom_run_line.run
    scope = 'production:' + str(line.pk)
    if task.scheduling_mode == 'operation':
        scope += ':segment:' + str(task.route_segment)
    return run.task_product, run.split_key, scope, line.quantity


def matches_task(selected, task):
    return (selected['workshopCode'] == task.workshop.code
        and ('routeSegment' not in selected or selected['routeSegment'] == task.route_segment)
        and (not selected.get('targetId') or str(selected['targetId']) in {
            str(source_for(task)[0].pk), str(task.assembly_line_id), str(task.production_line_id)}))


def attach(ctx, task, selections):
    require(task.ledger.enabled and task.issued_at and task.status != 'cancelled', '生产任务或账套已失效', status=409)
    product, split, scope, total_production = source_for(task)
    rows = [x for x in selections if matches_task(x, task)]
    seen = set()
    for selected in rows:
        require(str(selected['ownerId']) not in seen, '同一任务的材料归属重复')
        seen.add(str(selected['ownerId']))
        owner = WarehouseReservationOwner.objects.select_for_update().filter(pk=selected['ownerId'],
            ledger_id=task.ledger_id, task=task.procurement_task, product=product, split_key=split,
            status='active', owner_key__startswith='bom:').first()
        require(owner and owner.source_signature == selected['sourceSignature'], '材料预留不存在、已失效或 BOM 来源已变化', status=409)
        line = BomRunLine.objects.select_related('run', 'item').filter(pk=selected['runLineId'],
            run__task_product=product, run__split_key=split,
            run__confirmed_at__isnull=False).first()
        require(line and line.item_id and line.item.enabled and 'bom:' + disposition_source(line) == owner.owner_key,
            '材料必须来自该产品已确认的 BOM 预留', status=409)
        current = _confirmed_run(product, split)
        require(current is not None and current.pk == line.run_id,
            '已确认的拆料结果已更新，请重新打开生产窗口核对领料明细',
            code='BOM_RUN_STALE', status=409)
        basis = ReservationBasis(current)
        require(basis.matches(owner, line), 'BOM 用料依据已变化，请重新核对材料预留', status=409)
        amount = selected['totalQuantity']
        total = total_production or line.run.product_quantity
        existing = ProductionFeedingPlan.objects.filter(owner=owner, production_scope=scope, workshop=task.workshop).first()
        others = owner.feeding_plans.exclude(pk=existing.pk if existing else None)
        used = sum((x.material_quantity for x in others), ZERO)
        from ..bom.material_requirements import planned_quantities
        demand = planned_quantities(current)[line.pk]
        require(amount > 0 and amount + used <= demand - Decimal(owner.facts.get('legacyConsumedQuantity', owner.facts.get('consumedQuantity','0'))), '材料归属总量超过已确认 BOM 需求', status=409)
        require(bool(owner.facts.get('companyId')), '预留尚未确认公司归属', status=409)
        if existing:
            require(existing.material_quantity == amount and existing.production_quantity == total
                and existing.source_signature == owner.source_signature
                and (existing.bom_line_id == line.pk or basis.equivalent(existing.bom_line, line)),
                '已下发的材料归属及比例已冻结，请沿用原计划', status=409)
            plan = existing
        else:
            plan = ProductionFeedingPlan.objects.create(ledger_id=task.ledger_id, owner=owner, bom_line=line,
                workshop=task.workshop, production_scope=scope, material_quantity=amount, production_quantity=total,
                source_signature=owner.source_signature, source_snapshot={'itemId':str(line.item_id), 'code':line.item_code,
                    'name':line.item_name, 'unit':line.unit, 'specification':line.model}, created_by_user_id=ctx.user_id)
        if plan.task_lines.filter(task=task).exists():
            continue
        previous = list(plan.task_lines.select_related('task'))
        produced = sum((x.task.quantity for x in previous), ZERO)
        require(produced + task.quantity <= total, '生产下发数量超过材料计划基数', status=409)
        cumulative = ((produced + task.quantity) * amount / total).quantize(STEP, rounding=ROUND_DOWN)
        if produced + task.quantity == total:
            cumulative = amount
        quantity = cumulative - sum((x.quantity for x in previous), ZERO)
        if quantity >= 0:
            ProductionFeedingTaskLine.objects.create(ledger_id=task.ledger_id, plan=plan, task=task,
                quantity=quantity, created_by_user_id=ctx.user_id)
    if task.feeding_lines.filter(quantity__gt=0).exists():
        companies = {x.plan.owner.facts.get('companyId') for x in task.feeding_lines.select_related('plan__owner')}
        require(len(companies) == 1, '同一生产任务的领料公司不一致', status=409)
        item = task.production_line.item if task.production_line_id else product.item
        require(item and item.enabled, '生产对象缺少有效采购物料档案', status=409)
        publication, created = ProductionFeedingPublication.objects.get_or_create(task=task, defaults={
            'ledger_id':task.ledger_id, 'company_id':str(next(iter(companies))), 'created_by_user_id':ctx.user_id,
            'source_snapshot':{'itemId':str(item.pk), 'code':item.code, 'name':item.name, 'unit':item.unit, 'specification':item.model}})
        if not created:
            publication.status, publication.error = 'pending', ''
            touch(publication, ctx)


def attach_planned(ctx, task, selections, state):
    """Freeze BOM consumption now; link an actual hold only when it exists."""
    product, split, scope, production = source_for(task)
    run = _confirmed_run(product, split)
    target = str(task.production_line_id or task.assembly_line_id)
    expected = {row['runLineId']: row for row in state['materials'] if row['targetId'] == target}
    seen = set()
    for selected in (row for row in selections if matches_task(row, task)):
        key = str(selected['runLineId'])
        require(key in expected and key not in seen, '材料来源不属于本次下发或重复选择', status=409)
        seen.add(key)
        row = expected[key]
        material = run.lines.select_related('item').get(pk=key)
        require(material.item_id and material.item.enabled and selected['sourceSignature'] == run.source_signature,
            '材料身份或已确认 BOM 来源已变化', status=409)
        require(str(selected.get('ownerId') or '') == row['ownerId'], '材料预留来源已变化，请重新读取', status=409)
        amount = material.quantity if task.assembly_line_id else Decimal(row['quantity'])
        require(selected['totalQuantity'] == amount and amount > 0,
            '用料数量必须采用已确认 BOM 的计算需求', code='PRODUCTION_FEEDING_INCOMPLETE', status=409)
        total = production or run.product_quantity
        prior = existing_plan(material, scope, task.workshop)
        plan, created = (prior, False) if prior else ProductionFeedingPlan.objects.get_or_create(ledger_id=task.ledger_id,
            source_key=row['sourceKey'], production_scope=scope, workshop=task.workshop,
            defaults={'owner_id': row['ownerId'] or None, 'bom_line': material, 'material_quantity': amount,
                'production_quantity': total, 'source_signature': run.source_signature,
                'company_id': row['companyId'], 'coverage_mode': 'deferred' if state.get('deferredMaterials') else 'contract', 'created_by_user_id': ctx.user_id,
                'source_snapshot': {'itemId': str(material.item_id), 'code': material.item_code,
                    'name': material.item_name, 'unit': material.unit, 'specification': material.model}})
        require(plan.material_quantity == amount and plan.production_quantity == total
            and ReservationBasis(run).equivalent(plan.bom_line, material), '原用料比例已冻结，请沿用原计划', status=409)
        if plan.owner_id and plan.source_signature != plan.owner.source_signature:
            require(ReservationBasis(run).matches(plan.owner, material), '材料预留来源已变化', status=409)
            plan.source_signature = plan.owner.source_signature
            plan.save(update_fields=['source_signature'])
        if plan.task_lines.filter(task=task).exists():
            continue
        previous = list(plan.task_lines.exclude(task__status='cancelled').select_related('task'))
        produced = sum((line.task.quantity for line in previous), ZERO)
        require(produced + task.quantity <= total, '生产下发数量超过材料计划基数', status=409)
        cumulative = ((produced + task.quantity) * amount / total).quantize(STEP, rounding=ROUND_DOWN)
        if produced + task.quantity == total:
            cumulative = amount
        quantity = cumulative - sum((line.quantity for line in previous), ZERO)
        ProductionFeedingTaskLine.objects.create(ledger_id=task.ledger_id, plan=plan, task=task,
            quantity=quantity, created_by_user_id=ctx.user_id)
    # Six-decimal cumulative proration can give an early assembly batch a zero
    # share. It needs no warehouse requisition until an actual input is due.
    lines = list(task.feeding_lines.filter(quantity__gt=0).select_related('plan'))
    if lines and state.get('deferredMaterials'):
        from .arrival_refresh import publish_bound
        publish_bound(task)
        return
    if lines:
        companies = {line.plan.company_id or (line.plan.owner.facts.get('companyId') if line.plan.owner_id else '') for line in lines}
        require(len(companies) == 1 and all(companies), '同一生产任务的用料公司不一致或未确认', status=409)
        item = task.production_line.item if task.production_line_id else product.item
        require(item and item.enabled, '生产对象缺少有效采购物料档案', status=409)
        ProductionFeedingPublication.objects.get_or_create(task=task, defaults={
            'ledger_id': task.ledger_id, 'company_id': next(iter(companies)), 'created_by_user_id': ctx.user_id,
            'source_snapshot': {'itemId': str(item.pk), 'code': item.code, 'name': item.name,
                'unit': item.unit, 'specification': item.model}})


def attach_all(ctx, tasks, selections, *, coverage_state=None):
    # Repeated visits are distinct consuming tasks. The user must select the
    # actual segment; neither first visit nor latest task is a valid inference.
    for selected in selections:
        matches = [task for task in tasks if matches_task(selected, task)]
        require(len(matches) == 1, '请明确材料所属的本次生产明细、车间及工序段')
    for task in tasks:
        if coverage_state is not None:
            attach_planned(ctx, task, selections, coverage_state)
        else:
            attach(ctx, task, selections)


def detail(task):
    product, split, scope, _ = source_for(task)
    publication = task.feeding_publications.first()
    from .contract_coverage import execution_state
    arrival = execution_state(task)
    return {**arrival, 'feedingCandidates':[dict(row, targetId=str(task.assembly_line_id or task.production_line_id), scope=scope, routeSegment=task.route_segment) for row in candidates(product, split)], 'feedingLines':[
        {'id':str(x.pk), 'ownerId':str(x.plan.owner_id) if x.plan.owner_id else None, 'itemName':x.plan.bom_line.item_name,
            'quantity':str(x.quantity), 'unit':x.plan.bom_line.unit,
            'arrivalDate':arrival.get('arrivalDate') if arrival.get('automaticArrival') else (x.arrival_date.isoformat() if x.arrival_date else None),
            'originalArrivalDate':x.arrival_date.isoformat() if x.arrival_date else None,
            'issueSnapshot':x.issue_snapshot, 'coverageRevision':x.coverage_revision,
            'coverageHistory':[{'revision':row.revision, 'quantity':str(row.quantity), 'source':row.source_kind,
                'snapshot':row.snapshot} for row in x.issue_coverages.all()]}
            for x in task.feeding_lines.select_related('plan__bom_line').prefetch_related('issue_coverages')],
        'feedingSyncStatus':publication.status if publication else 'unlinked',
        'feedingSyncError':publication.error if publication else ''}
