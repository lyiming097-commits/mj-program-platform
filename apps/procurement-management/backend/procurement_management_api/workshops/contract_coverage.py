"""Sales production can reserve a commercial promise, never fictitious stock.

All writers serialize on the ledger. Frozen feeding quantities are the shared
budget (including legacy jobs); receipts fulfil a purchase promise, not a second
supply. Coverage records are immutable evidence of each issue/replacement.
"""
from collections import defaultdict
from decimal import Decimal, ROUND_DOWN

from ..bom.disposition_services import disposition_source
from ..bom.reservation_basis import ReservationBasis
from ..purchases.models import PurchaseAllocation, ReturnRequest, ArrivalFollowup
from ..purchases.source_quantities import assigned
from ..shared.errors import require, DomainError
from ..shared.services import signature
from ..warehouse_sync.models import WarehouseSyncBinding, WarehouseObjectBinding
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from .feeding_models import ProductionFeedingPlan, ProductionFeedingTaskLine

ZERO = Decimal(0)


def read_basis(run):
    from ..production.read_scope import read_once
    return read_once(('coverage-reservation-basis', run.pk, run.row_version), lambda: ReservationBasis(run))


def eligible(product):
    from ..production.read_scope import read_once
    def read():
        kinds = list(product.source_allocations.values_list('document__kind', flat=True))
        return bool(kinds) and all(kind == 'sales' for kind in kinds)
    return read_once(('contract-eligible', product.pk), read)


def active_lines(line):
    from ..production.read_scope import read_once, in_read_scope
    rows = ProductionFeedingTaskLine.objects.filter(
        plan__bom_line__run__task_product=line.run.task_product,
        plan__bom_line__run__split_key=line.run.split_key,
    ).exclude(task__status='cancelled').select_related('plan__bom_line__run', 'task', 'plan__owner').defer(
        'plan__bom_line__run__bom_source_snapshot')
    basis = read_basis(line.run)
    def load():
        result = list(rows.prefetch_related('issue_coverages'))
        if in_read_scope():
            from .arrival_models import ProductionArrival
            deferred = [row for row in result if row.plan.coverage_mode == 'deferred']
            arrivals = {row.production_line_id: row for row in ProductionArrival.objects.filter(
                production_line_id__in={row.task.production_line_id for row in deferred if row.task.production_line_id})} if deferred else {}
            for row in deferred:
                arrival = arrivals.get(row.task.production_line_id)
                row._read_allocated_quantity = sum((Decimal(a['quantity']) for basis in arrival.basis
                    if basis['feedingLineId'] == str(row.pk) for a in basis.get('allocations', [])), ZERO) if arrival else ZERO
        return result
    rows = read_once(('active-feeding', line.run.task_product_id, line.run.split_key), load)
    return [row for row in rows if disposition_source(row.plan.bom_line) == disposition_source(line)
        and basis.equivalent(row.plan.bom_line, line)]


def current_material(previous):
    from .feeding_services import _confirmed_run
    run = _confirmed_run(previous.run.task_product, previous.run.split_key)
    if not run:
        return None
    basis = ReservationBasis(run)
    return next((line for line in run.lines.all() if disposition_source(line) == disposition_source(previous)
        and basis.equivalent(previous, line)), None)


def contract_sources(line, *, allow_internal=False):
    """Only exact, ordered task allocations; never a whole contract's total."""
    from ..purchases.queries import contract_content
    from ..production.read_scope import read_once, in_read_scope
    product, run = line.run.task_product, line.run
    from ..bom.material_requirements import BUY
    if (not allow_internal and not eligible(product)) or line.source_type not in BUY:
        return []
    basis, result, checked = read_basis(run), [], {}
    allocations = PurchaseAllocation.objects.filter(ledger_id=run.ledger_id, task_id=product.task_id,
        task_product=product, allocation_kind='task', disposition__isnull=False,
        order__kind='purchase', order__status='ordered', order__ordered_contract__isnull=False, order__ordered_at__isnull=False,
    ).select_related('order__ordered_contract', 'order_line', 'disposition__bom_run_line__run').defer(
        'disposition__bom_run_line__run__bom_source_snapshot')
    inputs = None
    if in_read_scope():
        from .coverage_read_model import coverage_inputs
        inputs = coverage_inputs(run)
        allocations = inputs['by_source'].get(disposition_source(line), [])
    for allocation in allocations:
        original, purchase, order = allocation.disposition.bom_run_line, allocation.order_line, allocation.order
        merged = order._read_coverage_merged if inputs is not None else hasattr(order, 'merge_source')
        if (allocation.order_line.order_id != allocation.order_id or merged
                or disposition_source(original) != disposition_source(line) or not basis.equivalent(original, line)
                or not line.item_id or (purchase.item_id, purchase.unit, purchase.model) != (line.item_id, line.unit, line.model)):
            continue
        if order.pk not in checked:
            checked[order.pk] = read_once(('coverage-contract-valid', order.pk, order.row_version), lambda: (order.ordered_contract_id == order.generated_contract_id
                and order.ordered_contract.order_id == order.pk and order.ordered_contract.ledger_id == order.ledger_id
                and order.ordered_contract.content_signature == signature(contract_content(order))))
        if not checked[order.pk]:
            continue
        received = read_once(('coverage-received', purchase.pk), lambda: assigned(purchase, 'received_quantity')).get(allocation.pk, ZERO)
        # Returned/refunded goods do not silently become a new unreceived promise.
        returns = inputs['returns'][purchase.pk] if inputs is not None else sum((row.quantity for row in ReturnRequest.objects.filter(order_line=purchase).exclude(status='cancelled')), ZERO)
        returned_share = min(allocation.quantity, returns * allocation.quantity / purchase.quantity) if purchase.quantity else ZERO
        remaining = max(ZERO, allocation.quantity - received - returned_share).quantize(Decimal('.000001'), rounding=ROUND_DOWN)
        follow = inputs['followups'].get(purchase.pk) if inputs is not None else ArrivalFollowup.objects.filter(order_line=purchase).order_by('-created_at', '-id').first()
        expected = (follow.expected_arrival_date if follow and follow.expected_arrival_date else None) or purchase.required_date
        if expected is None and (len(order._read_contract_lines) if inputs is not None else order.lines.count()) == 1:
            expected = order.required_date
        result.append({'allocationId': str(allocation.pk), 'contractId': str(order.ordered_contract_id),
            'orderId': str(order.pk), 'contractNumber': order.contract_number or order.number,
            'quantity': str(remaining), 'arrivalDate': expected.isoformat() if expected else None,
            'orderVersion': str(order.row_version), 'lineVersion': str(purchase.row_version),
            'allocationQuantity': str(allocation.quantity), 'receivedQuantity': str(received),
            'returnedQuantity': str(returned_share), 'followupId': str(follow.pk) if follow else ''})
    return sorted(result, key=lambda row: (row['arrivalDate'] or '9999-12-31', row['allocationId']))


def budget(line, *, held_override=None):
    from ..production.read_scope import read_once
    return read_once(('coverage-budget', line.run_id, line.pk, held_override),
        lambda: _budget(line, held_override=held_override), mutable=True)


def _budget(line, *, held_override=None):
    from .issue_materials import held_capacity
    from ..production.read_scope import read_once, in_read_scope
    run, key = line.run, 'bom:' + disposition_source(line)
    owners = WarehouseReservationOwner.objects.filter(ledger_id=run.ledger_id,
        task_id=run.task_product.task_id, product=run.task_product, split_key=run.split_key)
    if in_read_scope():
        owner = read_once(('coverage-owners', run.ledger_id, run.task_product_id, run.split_key),
            lambda: {row.owner_key: row for row in owners}).get(key)
    else:
        owner = owners.filter(owner_key=key).first()
    raw = held_capacity(owner, line, run.source_signature, include_committed=True,
        basis=read_basis(run), held_override=held_override)
    active = active_lines(line)
    committed = sum((allocated_quantity(row) for row in active), ZERO)
    valid_ids = {(str(row.task_id), str(row.pk)) for row in active}
    if owner and raw:
        # Consumed stock only fulfils its original active production. Cancelled
        # or unrelated consumption never becomes a reusable physical budget.
        raw = max(ZERO, raw - sum((Decimal(row.get('consumedQuantity', '0'))
            for row in owner.facts.get('productionConsumptions', [])
            if (row.get('taskId'), row.get('feedingLineId')) not in valid_ids), ZERO))
    held, debt = max(ZERO, raw - committed), max(ZERO, committed - raw)
    sources = contract_sources(line)
    # Forecast changes may reorder candidates, but must not make an already
    # frozen allocation available to another batch. Honour current evidence
    # first; any remaining deficit consumes substitute capacity conservatively.
    occupied = defaultdict(lambda: ZERO)
    for feeding in active:
        for evidence in feeding.issue_coverages.all():
            if evidence.revision != feeding.coverage_revision or evidence.source_kind != 'contract':
                continue
            occupied[str(evidence.allocation_id)] += evidence.quantity
    for source in sources:
        used = min(debt, Decimal(source['quantity']), occupied[source['allocationId']])
        source['quantity'] = str(Decimal(source['quantity']) - used)
        debt -= used
    for source in sources:
        amount = Decimal(source['quantity'])
        used = min(debt, amount)
        source['quantity'] = str(amount - used)
        debt -= used
    company = str((owner.facts if owner and owner.status == 'active' else {}).get('companyId') or '')
    binding = read_once(('coverage-binding', run.ledger_id),
        lambda: WarehouseSyncBinding.objects.filter(ledger_id=run.ledger_id).first())
    mapped_company = ''
    if binding and binding.last_success_at and binding.warehouse_ids:
        query = WarehouseObjectBinding.objects.filter(ledger_id=run.ledger_id, company_id=binding.company_id, kind='material')
        if in_read_scope():
            def read_materials():
                lines = read_once(('production-input-lines', run.pk), lambda: list(run.lines.order_by('line_no')))
                result = {}
                for row in query.filter(target_id__in={row.item_id for row in lines if row.item_id}).order_by('created_at', 'pk'):
                    result.setdefault((str(row.target_id), row.unit), row)
                return result
            material = read_once(('coverage-material-bindings', run.pk, binding.company_id), read_materials).get((str(line.item_id), line.unit))
        else:
            material = query.filter(target_id=line.item_id, unit=line.unit).first()
        if material and material.external_id:
            mapped_company = binding.company_id
    company_conflict = bool(company and mapped_company and company != mapped_company)
    if not company:
        company = mapped_company
    return {'ownerId': str(owner.pk) if owner else '', 'companyId': company, 'sourceKey': key, 'physical': raw,
        'reserved': held, 'contracts': sources, 'debt': debt, 'committed': committed,
        'contractCompanyValid': bool(mapped_company) and not company_conflict,
        'basis': {'run': str(run.pk), 'signature': run.source_signature, 'source': key,
            'ownerId': str(owner.pk) if owner else '', 'ownerVersion': str(owner.row_version) if owner else '',
            'facts': owner.facts if owner else {}, 'committed': str(committed),
            'binding': binding.scope_signature if binding else '', 'mappedCompany': mapped_company,
            'companyConflict': company_conflict, 'contracts': sources}}


def evaluate(requirements):
    """requirements: target ID, confirmed BOM line, required input quantity."""
    pools, materials, reasons = {}, [], []
    for target, line, amount in requirements:
        pool = pools.setdefault(line.pk, budget(line)) if line.pk not in pools else pools[line.pk]
        held = pool['reserved']
        future = sum((Decimal(row['quantity']) for row in pool['contracts']), ZERO)
        remaining, allocations = amount, []
        stock = min(remaining, held)
        if stock:
            allocations.append({'kind': 'reservation', 'ownerId': pool['ownerId'], 'quantity': str(stock)})
            pool['reserved'] -= stock
            remaining -= stock
        for source in pool['contracts']:
            quantity = min(remaining, Decimal(source['quantity']))
            if quantity:
                allocations.append({**source, 'kind': 'contract', 'quantity': str(quantity)})
                source['quantity'] = str(Decimal(source['quantity']) - quantity)
                remaining -= quantity
        dates = [row['arrivalDate'] for row in allocations if row['kind'] == 'contract']
        estimated = max(dates) if dates and all(dates) else None
        row = {'targetId': str(target), 'runLineId': str(line.pk), 'ownerId': pool['ownerId'],
            'sourceKey': pool['sourceKey'], 'sourceSignature': line.run.source_signature,
            'companyId': pool['companyId'], 'itemName': line.item_name, 'itemCode': line.item_code,
            'unit': line.unit, 'quantity': str(amount), 'reservedQuantity': str(held),
            'contractQuantity': str(future), 'availableQuantity': str(held + future),
            'shortageQuantity': str(remaining), 'arrivalDate': estimated, 'allocations': allocations}
        materials.append(row)
        if remaining:
            reasons.append(f'{line.item_name}：需求 {amount}，有效预留 {held}，可用在途合同 {future}，缺少 {remaining} {line.unit}')
        if dates and not pool['contractCompanyValid']:
            reasons.append(f'{line.item_name}：缺少已确认的仓储公司或物料绑定，请先完成仓储同步')
    state = {'canIssue': not reasons, 'reasons': reasons, 'materials': materials,
        'contractCoverage': True, 'usesContracts': any(a['kind'] == 'contract' for row in materials for a in row['allocations'])}
    # Copy immutable evidence: mutable allocation of the pool must not affect the token.
    state['coverageSignature'] = signature({'materials': materials, 'basis': [pool['basis'] for pool in pools.values()]})
    return state


def validate(state, data):
    if not state.get('contractCoverage'):
        return {}
    provided = data.get('coverageSignature')
    if provided and provided != state['coverageSignature']:
        raise DomainError('采购合同、到料计划或库存覆盖已变化，请重新读取；草稿已保留',
            code='PRODUCTION_COVERAGE_CHANGED', status=409, detail=state)
    require(not state['usesContracts'] or provided, '本次需按合同在途量下发，请到新版桌面确认覆盖量和到料日期',
        code='PRODUCTION_COVERAGE_CONFIRMATION_REQUIRED', status=409)
    dates = {str(row['targetId']): row['arrivalDate'] for row in data.get('arrivalDates', [])}
    targets = {row['targetId'] for row in state['materials']}
    require(set(dates) <= targets, '到料日期不属于本次生产明细')
    for row in state['materials']:
        if any(a['kind'] == 'contract' for a in row['allocations']):
            require(dates.get(row['targetId']), f"{row['itemName']}：请确认该生产行的到料日期",
                code='PRODUCTION_ARRIVAL_DATE_REQUIRED', status=409)
    return dates


def candidates(state, product, split_key=''):
    """Include commercial-only inputs which do not have a reservation owner yet."""
    return [dict(ownerId=row['ownerId'] or None, runLineId=row['runLineId'],
        sourceSignature=row['sourceSignature'], targetId=row['targetId'],
        productId=str(product.pk), productName=product.item_name, splitKey=split_key,
        scope='production:' + row['targetId'], itemName=row['itemName'], itemCode=row['itemCode'],
        unit=row['unit'], demandQuantity=row['quantity'], requiredQuantity=row['quantity'],
        reservedQuantity=row['reservedQuantity'], contractQuantity=row['contractQuantity'],
        availableQuantity=row['availableQuantity'], allocatedQuantity='0', plans=[],
        arrivalDate=row['arrivalDate'], coveragePending=True, deferredDemand=bool(state.get('deferredMaterials'))) for row in state['materials']]


def arrival_summary(state, target):
    rows = [row for row in state.get('materials', []) if row['targetId'] == str(target)]
    contracts = [source for row in rows for source in row.get('allocations', []) if source['kind'] == 'contract']
    dates = [source['arrivalDate'] for source in contracts]
    return {'arrivalDate': max(dates) if dates and all(dates) else None,
        'arrivalState': 'ready' if rows and not contracts and all(Decimal(row['shortageQuantity']) == 0 for row in rows) else 'waiting',
        'arrivalBasis': rows}


def freeze(ctx, state, tasks, dates):
    by_target = defaultdict(list)
    for task in tasks:
        by_target[str(task.production_line_id or task.assembly_line_id)].append(task)
    for row in state['materials']:
        feeding = [line for task in by_target[row['targetId']] for line in task.feeding_lines.select_related('plan')
            if str(line.plan.bom_line_id) == row['runLineId']]
        require(sum((line.quantity for line in feeding), ZERO) == Decimal(row['quantity']),
            '请将全部生产用料按计算需求确认到实际耗用工序', code='PRODUCTION_FEEDING_INCOMPLETE', status=409)
        for line in feeding:
            line.arrival_date = dates.get(row['targetId'])
            line.issue_snapshot = {'arrivalDate': str(line.arrival_date or ''), 'suggestedArrivalDate': row['arrivalDate'],
                'coverageSignature': state['coverageSignature'], 'materials': row, 'operatorUserId': ctx.user_id}
            line.save(update_fields=['arrival_date', 'issue_snapshot'])
            # An input is assigned to exactly one consuming segment, never copied across workshops.
            from .coverage_records import record
            record(ctx, line, row['allocations'])
    # Printable documents retain the exact date confirmed at issuance.
    from .production_sheets.models import ProductionTaskSheetLine, ProductionTaskSheet
    from ..shared.services import touch
    from ..audit.services import log
    sheet_ids = set()
    production_ids = {str(task.production_line_id) for task in tasks if task.production_line_id}
    for row in ProductionTaskSheetLine.objects.filter(production_line_id__in=production_ids):
        if str(row.production_line_id) in dates:
            row.arrival_date = dates[str(row.production_line_id)]
            row.save(update_fields=['arrival_date'])
            sheet_ids.add(row.sheet_id)
    for sheet in ProductionTaskSheet.objects.filter(pk__in=sheet_ids).order_by('pk'):
        touch(sheet, ctx)
        log(ctx, sheet, 'confirm_production_arrival_dates', {'dates': {key: str(value or '') for key,value in dates.items()},
            'coverageSignature': state['coverageSignature']})


def preserve(product, split_key='', *, held_overrides=None):
    """Run inside a writer's transaction, after its tentative local changes."""
    if not eligible(product):
        return
    from .feeding_services import _confirmed_run
    run = _confirmed_run(product, split_key)
    if not run:
        return
    failures = []
    for row in ProductionFeedingTaskLine.objects.filter(
            plan__bom_line__run__task_product=product, plan__bom_line__run__split_key=split_key).exclude(
            task__status='cancelled').exclude(issue_snapshot={}).select_related('plan__bom_line__run'):
        if row.plan.coverage_mode != 'deferred' and not current_material(row.plan.bom_line):
            failures.append({'itemName':row.plan.bom_line.item_name, 'unit':row.plan.bom_line.unit,
                'shortageQuantity':str(row.quantity), 'taskIds':[str(row.task_id)], 'reason':'已下发用料的 BOM 来源已变化'})
    for line in run.lines.all():
        active = [row for row in active_lines(line) if row.issue_snapshot.get('coverageSignature')]
        if not active:
            continue
        key = 'bom:' + disposition_source(line)
        pool = budget(line, held_override=(held_overrides or {}).get(key))
        missing = pool['debt']
        if missing:
            failures.append({'itemName': line.item_name, 'unit': line.unit, 'shortageQuantity': str(missing),
                'taskIds': sorted({str(row.task_id) for row in active})})
    if failures:
        raise DomainError('本操作会使已下发生产失去材料覆盖，请先补足有效合同或预留，或撤销对应生产',
            code='PRODUCTION_COVERAGE_IN_USE', status=409, detail={'materials': failures})


def bind_pending(owner):
    """A real warehouse fact may complete a planned identity; it never creates stock."""
    if owner.status != 'active' or not owner.facts.get('companyId'):
        return
    from .feeding_services import _confirmed_run
    run = _confirmed_run(owner.product, owner.split_key)
    if not run:
        return
    current = next((line for line in run.lines.all() if 'bom:' + disposition_source(line) == owner.owner_key), None)
    basis = ReservationBasis(run)
    if not current or not basis.matches(owner, current):
        return
    plans = ProductionFeedingPlan.objects.filter(ledger_id=owner.ledger_id,
        bom_line__run__task_product=owner.product, bom_line__run__split_key=owner.split_key).select_related('bom_line__run')
    for plan in plans:
        company = plan.company_id or (plan.owner.facts.get('companyId') if plan.owner_id else '')
        if (plan.coverage_mode not in ('contract','deferred') and not plan.task_lines.exclude(issue_snapshot={}).exists()
                or (company != str(owner.facts['companyId']) and (plan.coverage_mode != 'deferred' or bool(company))) or not basis.equivalent(plan.bom_line, current)):
            continue
        if plan.owner_id == owner.pk and plan.source_signature == owner.source_signature:
            continue
        plan.owner, plan.source_signature = owner, owner.source_signature
        plan.save(update_fields=['owner', 'source_signature'])
        if plan.coverage_mode == 'deferred':
            from .arrival_refresh import publish_bound
            for task in (row.task for row in plan.task_lines.select_related('task')):
                publish_bound(task)
        from .feeding_models import ProductionFeedingPublication
        from django.db.models import F
        ProductionFeedingPublication.objects.filter(task__feeding_lines__plan=plan).update(
            row_version=F('row_version') + 1, status='pending', error='')


def execution_state(task):
    if task.production_line_id:
        from .arrival_refresh import read_many
        automatic = read_many([task.production_line_id]).get(str(task.production_line_id))
        if automatic:
            pending = automatic['arrivalState'] != 'ready'
            return {**automatic, 'materialIssueState':'waiting' if pending else 'reserved',
                'materialIssueLabel':'已下发·待到料' if pending else '已下发',
                'latestExpectedArrivalDate':automatic['arrivalDate'], 'materialCoverageRisks':automatic['arrivalReasons']}
        # Completed, cancelled and externally owned history is read from the
        # original issue evidence, never recomputed against today's sources.
        frozen=list(task.feeding_lines.exclude(issue_snapshot={}))
        if not frozen:
            return {}
        dates=[row.arrival_date.isoformat() for row in frozen if row.arrival_date]
        pending=any(row.issue_snapshot.get('deferredMaterials') for row in frozen) or any(source.get('kind')=='contract' for row in frozen
            for source in row.issue_snapshot.get('materials',{}).get('allocations',[]))
        return {'materialIssueState':'waiting' if pending else 'reserved',
            'materialIssueLabel':'已下发·待到料' if pending else '已下发',
            'arrivalDate':max(dates) if dates else None,
            'latestExpectedArrivalDate':None,'materialCoverageRisks':[]}
    rows = list(task.feeding_lines.select_related('plan__owner', 'plan__bom_line__run'))
    if not any(row.issue_snapshot.get('coverageSignature') for row in rows):
        return {}
    materials = [current_material(row.plan.bom_line) for row in rows if row.quantity > 0]
    pools = [budget(material) for material in materials if material]
    pending = any(material is None for material in materials) or any(pool['physical'] < pool['committed'] for pool in pools)
    dates = [row.arrival_date.isoformat() for row in rows if row.arrival_date]
    latest_dates, risks = [], []
    for material, pool in zip((material for material in materials if material), pools):
        remaining = max(ZERO, pool['committed'] - pool['physical'])
        for source in contract_sources(material):
            used = min(remaining, Decimal(source['quantity']))
            if used:
                latest_dates.append(source['arrivalDate'])
                remaining -= used
    latest = max(latest_dates) if latest_dates and all(latest_dates) else None
    from django.utils import timezone
    if latest and task.required_date and latest > task.required_date.isoformat():
        risks.append('最新采购预计齐备日期晚于生产交期')
    if pending and latest and latest < timezone.localdate().isoformat():
        risks.append('采购预计到料日期已经逾期')
    if dates and latest and max(dates) < latest:
        risks.append('确认的到料日期早于最新采购预计日期，请跟进到货安排')
    if any(material is None for material in materials) or any(pool['debt'] > 0 for pool in pools):
        risks.append('当前有效预留及合同覆盖不足，请核对采购和仓储事实')
    return {'materialIssueState': 'waiting' if pending else 'reserved',
        'materialIssueLabel': '已下发·待到料' if pending else '已下发',
        'arrivalDate': max(dates) if dates else None,
        'latestExpectedArrivalDate': latest, 'materialCoverageRisks': risks}


def issued_arrivals(*, production_ids=(), assembly_ids=()):
    """Original readiness for printable rows, batched without changing history."""
    from django.db.models import Q
    if not production_ids and not assembly_ids:
        return {}
    rows = ProductionFeedingTaskLine.objects.filter(Q(task__production_line_id__in=production_ids)
        | Q(task__assembly_line_id__in=assembly_ids)).exclude(issue_snapshot={}).values_list(
            'task__production_line_id','task__assembly_line_id','issue_snapshot')
    grouped = defaultdict(list)
    for production, assembly, snapshot in rows:
        if snapshot.get('coverageSignature'):
            grouped[str(production or assembly)].append(snapshot)
    return {key:{'arrivalState':'waiting' if any(source['kind']=='contract'
        for snapshot in snapshots for source in snapshot['materials']['allocations']) else 'ready'}
        for key,snapshots in grouped.items()}


def allocated_quantity(feeding):
    """Unfunded deferred demand does not occupy physical or commercial supply."""
    if feeding.plan.coverage_mode != 'deferred':
        return feeding.quantity
    if hasattr(feeding, '_read_allocated_quantity'):
        return feeding._read_allocated_quantity
    from .arrival_models import ProductionArrival
    row = ProductionArrival.objects.filter(production_line_id=feeding.task.production_line_id).first()
    if not row:
        return ZERO
    return sum((Decimal(a['quantity']) for basis in row.basis if basis['feedingLineId']==str(feeding.pk)
        for a in basis.get('allocations',[])), ZERO)
