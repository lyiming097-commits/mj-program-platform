"""Freeze complete production demand without requiring advance stock or contracts."""
from collections import defaultdict
from decimal import Decimal, ROUND_UP, localcontext

from ..bom.disposition_services import disposition_source
from ..bom.material_requirements import production_inputs
from ..bom.reservation_basis import ReservationBasis
from ..shared.errors import DomainError
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..warehouse_sync.reservations.material_identity import outbound_allocations

ZERO, STEP = Decimal(0), Decimal('0.000001')


def held_capacity(owner, line, signature, *, include_committed=False, basis=None, held_override=None):
    from .material_readiness import _quantity
    if not owner or owner.status != 'active' or signature != line.run.source_signature:
        return ZERO
    if not (basis or ReservationBasis(line.run)).matches(owner, line):
        return ZERO
    facts = owner.facts
    if not isinstance(facts, dict) or not facts.get('companyId') or facts.get('cancelRequested') or facts.get('frozenByCommandId'):
        return ZERO
    allocations = facts.get('allocations')
    if not isinstance(allocations, list) or any(not isinstance(row, dict) for row in allocations):
        return ZERO
    held = [_quantity(row.get('heldQuantity')) for row in outbound_allocations(owner, line, allocations)]
    consumptions = facts.get('productionConsumptions', [])
    if not isinstance(consumptions, list) or any(not isinstance(row, dict) for row in consumptions):
        return ZERO
    consumed = [_quantity(row.get('consumedQuantity')) for row in consumptions]
    total = _quantity(facts.get('consumedQuantity', '0'))
    if total is None or any(value is None for value in held+consumed) or sum(consumed, ZERO) > total:
        return ZERO
    if include_committed:
        # A proposed local hold change may replace only residual reservations,
        # after validating the original warehouse identity and consumed facts.
        return (Decimal(held_override) if held_override is not None else sum(held, ZERO)) + sum(consumed, ZERO)
    from .contract_coverage import allocated_quantity
    from .feeding_models import ProductionFeedingTaskLine
    # Keep the established whole-plan budget for assembly/legacy plans.
    # Only the new deferred mode occupies its actually allocated coverage.
    committed = sum((plan.material_quantity for plan in owner.feeding_plans.exclude(
        production_scope__startswith='external:',task_lines__task__status='cancelled')
        .exclude(coverage_mode='deferred').distinct()), ZERO)
    committed += sum((allocated_quantity(row) for row in ProductionFeedingTaskLine.objects.filter(
        plan__owner=owner,plan__coverage_mode='deferred').exclude(task__status='cancelled')
        .exclude(plan__production_scope__startswith='external:').select_related('plan','task')), ZERO)
    # Prior actual issues are already spent, never reusable inventory. They only
    # reduce the outstanding amount of their original frozen feeding plans.
    return max(ZERO, sum(held, ZERO) - max(ZERO, committed-sum(consumed, ZERO)))


def availability(order, *, lock=False):
    run, source, inputs = production_inputs(order)
    reasons, materials = [], []
    if not source:
        reasons.append('缺少该自制件有效的已确认 BOM 来源或生产数量，请先核对 BOM')
        return {'canIssue': False, 'reasons': reasons, 'materials': materials}
    # Production issuance freezes demand only. Actual holds and contract promises
    # are allocated asynchronously; no warehouse access or commercial gate here.
    from ..catalogs.models import Item
    items=Item.objects.in_bulk([line.item_id for line in inputs if line.item_id])
    owners={owner.owner_key:owner for owner in WarehouseReservationOwner.objects.filter(
        ledger_id=order.ledger_id,task=order.task,product=run.task_product,split_key=run.split_key,
        owner_key__in=['bom:'+disposition_source(line) for line in inputs])}
    basis=ReservationBasis(run)
    for output in order.lines.select_related('item'):
        if not output.item_id or not output.item.enabled or not output.unit or output.unit != output.item.unit:
            reasons.append(f'{output.item_name}：生产物料已停用、未匹配或单位不一致')
        for line in inputs:
            item=items.get(line.item_id)
            if not item or not item.enabled or not line.unit or line.unit != item.unit:
                reasons.append(f'{line.item_name}：用料已停用、未匹配或单位不一致')
            with localcontext() as context:
                context.prec = 64
                amount = (line.quantity * output.quantity / source.quantity).quantize(STEP, rounding=ROUND_UP)
            # An owner is an identity, never proof of a reservation quantity.
            owner=owners.get('bom:'+disposition_source(line))
            valid = owner and owner.status == 'active' and basis.matches(owner, line)
            materials.append({'targetId':str(output.pk), 'runLineId':str(line.pk),
                'sourceKey':'bom:'+disposition_source(line), 'sourceSignature':run.source_signature,
                'ownerId':str(owner.pk) if valid else '', 'companyId':'',
                'itemName':line.item_name, 'itemCode':line.item_code, 'unit':line.unit,
                'quantity':str(amount), 'reservedQuantity':'0', 'contractQuantity':'0',
                'availableQuantity':'0', 'shortageQuantity':str(amount), 'allocations':[], 'arrivalDate':None})
    return {'canIssue':not reasons, 'reasons':reasons, 'materials':materials,
        'contractCoverage':True, 'deferredMaterials':True, 'automaticArrival':True,
        'waitingReason':'下发后按真实预留和已下单合同自动计算到料日期'}


def require_ready(order, data=None):
    state = availability(order, lock=True)
    if not state['canIssue']:
        raise DomainError('材料未齐备，不能下达生产：'+'；'.join(state['reasons']),
            code='PRODUCTION_MATERIALS_NOT_READY', status=409, detail=state)
    if data is not None and not state.get('deferredMaterials'):
        from .contract_coverage import validate
        validate(state, data)
    return state


def require_assignment(state, tasks):
    if state.get('contractCoverage'):
        actual = defaultdict(lambda: ZERO)
        for task in tasks:
            for line in task.feeding_lines.select_related('plan'):
                actual[(str(task.production_line_id), str(line.plan.bom_line_id))] += line.quantity
        expected = {(row['targetId'], row['runLineId']): Decimal(row['quantity']) for row in state['materials']}
        if actual != expected:
            raise DomainError('请确认全部用料及实际耗用工序，不能漏选或修改数量', code='PRODUCTION_FEEDING_INCOMPLETE', status=409, detail=state)
        return
    actual = defaultdict(lambda: ZERO)
    for task in tasks:
        for line in task.feeding_lines.select_related('plan'):
            actual[(str(task.production_line_id), str(line.plan.owner_id))] += line.quantity
    expected = {(row['targetId'], row['ownerId']): Decimal(row['quantity']) for row in state['materials']}
    if actual != expected:
        raise DomainError('请将全部生产用料按计算需求确认到实际耗用工序；不能漏选材料或修改用料数量',
            code='PRODUCTION_FEEDING_INCOMPLETE', status=409, detail=state)
