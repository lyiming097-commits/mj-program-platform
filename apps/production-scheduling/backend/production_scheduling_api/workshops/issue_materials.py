"""Require all production inputs to be held before creating executable workshop jobs."""
from collections import defaultdict
from decimal import Decimal, ROUND_UP, localcontext

from ..bom.disposition_services import disposition_source
from ..bom.material_requirements import production_inputs
from ..bom.reservation_basis import ReservationBasis
from ..shared.errors import DomainError
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..warehouse_sync.reservations.material_identity import outbound_allocations

ZERO, STEP = Decimal(0), Decimal('0.000001')


def held_capacity(owner, line, signature, *, include_committed=False, basis=None):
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
        return sum(held, ZERO) + sum(consumed, ZERO)
    committed = sum((plan.material_quantity for plan in owner.feeding_plans.all()), ZERO)
    # Prior actual issues are already spent, never reusable inventory. They only
    # reduce the outstanding amount of their original frozen feeding plans.
    return max(ZERO, sum(held, ZERO) - max(ZERO, committed-sum(consumed, ZERO)))


def availability(order, *, lock=False):
    run, source, inputs = production_inputs(order)
    reasons, materials = [], []
    if not source:
        reasons.append('缺少该自制件有效的已确认 BOM 来源或生产数量，请先核对 BOM')
        return {'canIssue': False, 'reasons': reasons, 'materials': materials}
    if not inputs:
        return {'canIssue': True, 'reasons': reasons, 'materials': materials}
    query = WarehouseReservationOwner.objects.filter(ledger_id=order.ledger_id, task=order.task,
        product=run.task_product, split_key=run.split_key, owner_key__in=['bom:'+disposition_source(line) for line in inputs])
    if lock:
        query = query.select_for_update()
    owners = {owner.owner_key: owner for owner in query}
    basis = ReservationBasis(run)
    budgets = {}
    with localcontext() as context:
        context.prec = 64
        for output in order.lines.all():
            for line in inputs:
                required = (line.quantity * output.quantity / source.quantity).quantize(STEP, rounding=ROUND_UP)
                owner = owners.get('bom:'+disposition_source(line))
                if line.pk not in budgets:
                    budgets[line.pk] = held_capacity(owner, line, run.source_signature, basis=basis)
                available = budgets[line.pk]
                budgets[line.pk] = max(ZERO, available-required)
                shortage = max(ZERO, required-available)
                materials.append({'targetId': str(output.pk), 'runLineId': str(line.pk),
                    'ownerId': str(owner.pk) if owner else '', 'itemName': line.item_name,
                    'itemCode': line.item_code, 'unit': line.unit, 'quantity': str(required),
                    'availableQuantity': str(available), 'shortageQuantity': str(shortage)})
                if shortage:
                    reasons.append(f'{line.item_name}：生产需 {required}，本任务可用预留 {available}，缺少 {shortage} {line.unit}；请先采购入库并保存库存使用计划')
    return {'canIssue': not reasons, 'reasons': reasons, 'materials': materials}


def require_ready(order):
    state = availability(order, lock=True)
    if not state['canIssue']:
        raise DomainError('材料未齐备，不能下达生产：'+'；'.join(state['reasons']),
            code='PRODUCTION_MATERIALS_NOT_READY', status=409, detail=state)
    return state


def require_assignment(state, tasks):
    actual = defaultdict(lambda: ZERO)
    for task in tasks:
        for line in task.feeding_lines.select_related('plan'):
            actual[(str(task.production_line_id), str(line.plan.owner_id))] += line.quantity
    expected = {(row['targetId'], row['ownerId']): Decimal(row['quantity']) for row in state['materials']}
    if actual != expected:
        raise DomainError('请将全部生产用料按计算需求确认到实际耗用工序；不能漏选材料或修改用料数量',
            code='PRODUCTION_FEEDING_INCOMPLETE', status=409, detail=state)
