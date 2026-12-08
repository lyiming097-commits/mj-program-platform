"""Bound production by actual issues to this task, never by shared stock totals."""
from decimal import Decimal, InvalidOperation, ROUND_DOWN, localcontext
from ..bom.material_requirements import production_inputs
from ..shared.errors import DomainError
from .feeding_models import ProductionFeedingTaskLine

ZERO = Decimal(0)
STEP = Decimal('0.000001')


def _quantity(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result >= 0 and result.as_tuple().exponent >= -6 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _consumed(line):
    owner = line.plan.owner
    if owner.source_signature != line.plan.source_signature:
        return ZERO, '材料来源已变化，请核对原领料计划'
    facts = owner.facts
    if not isinstance(facts, dict):
        return ZERO, '仓储实领事实无效，请刷新仓储事实'
    rows = facts.get('productionConsumptions')
    if not isinstance(rows, list):
        return ZERO, '尚未取得按生产任务区分的仓储实领明细'
    total, seen = ZERO, set()
    for row in rows:
        if not isinstance(row, dict):
            return ZERO, '仓储实领明细无效，请刷新仓储事实'
        key = row.get('taskId'), row.get('feedingLineId')
        amount = _quantity(row.get('consumedQuantity'))
        if not all(isinstance(value, str) and value for value in key) or key in seen or amount is None:
            return ZERO, '仓储实领明细无效或重复，请刷新仓储事实'
        seen.add(key)
        total += amount
    consumed = _quantity(facts.get('consumedQuantity'))
    if consumed is None or total > consumed:
        return ZERO, '仓储实领明细与累计数量不一致，请刷新仓储事实'
    match = next((row for row in rows if row['taskId'] == str(line.task_id)
        and row['feedingLineId'] == str(line.pk)), None)
    actual = _quantity(match['consumedQuantity']) if match else ZERO
    return min(actual, line.quantity), ''


def _needs_assignment(task):
    if task.assembly_line_id:
        # Assembly without direct inputs is governed by its existing kit check.
        # Raw inputs assigned to the manufactured components are not consumed again.
        return False
    if not task.production_line_id:
        return True
    _, source, inputs = production_inputs(task.production_line.order)
    if not source:
        return True
    if not inputs:
        return False
    # Other segments may consume the input. They are constrained when reporting
    # that segment; non-consuming segments still obey predecessor quantities.
    siblings = ProductionFeedingTaskLine.objects.filter(
        task__production_line_id=task.production_line_id)
    if siblings.exclude(task__status='cancelled').exists():
        return False
    return True


def readiness(task):
    if task.plan_details.get("integrationBatchId"):
        from ..production_bridge.execution import readiness as external_readiness
        return external_readiness(task)
    lines = list(task.feeding_lines.select_related('plan__owner', 'plan__bom_line'))
    if not lines:
        required = _needs_assignment(task)
        return {'required': required, 'state': 'unassigned' if required else 'not_required',
            'readyQuantity': str(ZERO if required else task.quantity),
            'reasons': ['尚未确认本生产对象的领料归属，请先确认领料明细'] if required else [], 'materials': []}
    ready, reasons, materials = task.quantity, [], []
    precision = STEP if task.scheduling_mode == 'operation' else Decimal(1)
    with localcontext() as decimal_context:
        decimal_context.prec = 64
        for line in lines:
            # A zero share is valid for early batches of a six-decimal plan.
            consumed, problem = _consumed(line) if line.quantity > 0 else (ZERO, '')
            capacity = min(task.quantity, (consumed * task.quantity / line.quantity).quantize(
                precision, rounding=ROUND_DOWN)) if line.quantity > 0 else task.quantity
            ready = min(ready, capacity)
            name = line.plan.bom_line.item_name
            if problem:
                reasons.append(f'{name}：{problem}')
            elif capacity < task.quantity:
                reasons.append(f'{name}：本任务实领 {consumed}，需求 {line.quantity} {line.plan.bom_line.unit}')
            materials.append({'feedingLineId': str(line.pk), 'ownerId': str(line.plan.owner_id),
                'itemName': name, 'unit': line.plan.bom_line.unit,
                'quantity': str(line.quantity), 'consumedQuantity': str(consumed), 'readyQuantity': str(capacity)})
    return {'required': True, 'state': 'ready' if ready >= task.quantity else 'partial' if ready > 0 else 'waiting',
        'readyQuantity': str(ready), 'reasons': reasons, 'materials': materials}


def report_limit(task, current_limit):
    material = readiness(task)
    return min(current_limit, Decimal(material['readyQuantity'])), material


def require_report_quantity(material, completed, quantity):
    ready = Decimal(material['readyQuantity'])
    exhausted = quantity is None and completed >= ready
    exceeded = quantity is not None and completed + quantity > ready
    if material['required'] and (exhausted or exceeded):
        raise DomainError('材料不足，暂不能报工：' + '；'.join(material['reasons']),
            code='MATERIAL_NOT_READY', status=409, detail=material)
