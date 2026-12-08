"""Assembly scope comes from the task's supply path, never live archive defaults.

Finished goods consume delivery demand without creating assembly output. Quantities
already issued to a workshop retain their real execution, even for legacy data.
"""
from decimal import Decimal

from ..shared.reading import read_rows
from ..purchases.finished_allocations import finished_allocations
from ..tasks.flow_preparation import execution_supply, registrations
from ..warehouse_sync.reservations.projection import stock_plan

ZERO, ONE = Decimal(0), Decimal(1)


def _finished_quantity(product, split_key, rows):
    allocations = list(read_rows(product, 'direct_purchase_allocations',
        finished_allocations().filter(task_product=product)
        .select_related('order').only('id', 'quantity', 'order_id', 'order_line_id', 'order__status')))
    active = [row for row in allocations if
              (getattr(row, '_assembly_order_status') if hasattr(row, '_assembly_order_status')
               else row.order.status) not in {'cancelled', 'merged'}]
    remaining = {row.pk: row.quantity for row in active}
    finished, unlinked, referenced = ZERO, ZERO, set()
    for row in rows:
        if row.action != 'finished':
            continue
        line_ids = {str(ref['lineId']) for ref in row.execution_refs
                    if ref.get('type') == 'purchase' and ref.get('lineId')}
        order_ids = {str(ref['id']) for ref in row.execution_refs
                     if ref.get('type') == 'purchase' and ref.get('id')}
        if not line_ids and not order_ids:
            unlinked += row.quantity
            continue
        matches = {a.pk for a in allocations if str(a.order_line_id) in line_ids
                   or not line_ids and str(a.order_id) in order_ids}
        referenced.update(matches)
        needed = row.quantity
        for allocation in active:
            if allocation.pk not in matches:
                continue
            quantity = min(needed, remaining[allocation.pk])
            finished += quantity
            remaining[allocation.pk] -= quantity
            needed -= quantity
    if not split_key:
        # Older registrations may omit purchase references. Their matching
        # allocation is another record of the same quantity, not extra demand.
        unlinked = max(unlinked, sum((row.quantity for row in active if row.pk not in referenced), ZERO))
    return finished + unlinked


def target_requirement(product, target=None, *, committed_quantity=ZERO):
    if target:
        committed_quantity = max(committed_quantity, target.manual_completed_quantity)
    split_key = target.split_key if target else ''
    quantity = target.required_quantity if target else product.quantity
    supply = execution_supply(target) if target else product.supply
    rows = registrations(product, split_key)
    finished = _finished_quantity(product, split_key, rows)
    stock = stock_plan(product, split_key, rows)['planned']
    skipped = min(quantity, stock + finished)
    material_path = any(row.action in {'parts', 'production'} for row in rows)
    if supply != 'make' and not material_path:
        skipped = quantity
    required = min(quantity, max(quantity - skipped, committed_quantity))
    skipped = quantity - required
    return {
        'required': required > ZERO, 'skipped': required == ZERO,
        'requiredQuantity': required, 'skippedQuantity': skipped,
        'reason': '成品直接交付，无需装配' if required == ZERO else
                  '仅剩余自制数量需要装配' if skipped else '按零部件及生产路径办理装配',
    }


def target_completion(product, target, workshops):
    facts = workshops.get('assemblyTargets', {}).get(str(target.pk), {}) if target else {}
    completed = Decimal(facts.get('completedQuantity', '0'))
    committed = Decimal(facts.get('committedQuantity', '0'))
    requirement = target_requirement(product, target, committed_quantity=committed)
    required = requirement['requiredQuantity']
    ratio = min(ONE, completed / required) if required else ONE
    actual_percent = (100 if ratio >= ONE else min(99, round(ratio * 100))) if required else 0
    return {**requirement, 'completedQuantity': completed,
            'manualCompletedQuantity': target.manual_completed_quantity if target else ZERO,
            'manualCompletion': target.manual_completion if target else {},
            'remainingQuantity': max(ZERO, required - completed), 'percent': actual_percent,
            'status': 'skipped' if not required else 'completed' if ratio >= ONE else
                      'processing' if completed else 'pending', 'ratio': ratio}


def summarize(targets):
    required = [row for row in targets if row['required']]
    ratio = sum((row['ratio'] for row in required), ZERO) / len(required) if required else ONE
    summary = {'required': bool(required), 'skipped': not required, 'ratio': ratio,
               'percent': (100 if ratio >= ONE else min(99, round(ratio * 100))) if required else 0,
               'status': 'skipped' if not required else 'completed' if ratio >= ONE else
                         'processing' if ratio > ZERO else 'pending',
               'reason': '成品直接交付，无需装配' if not required else '按需装配的产品计算进度'}
    return {**summary, **targets[0]} if len(targets) == 1 else summary
