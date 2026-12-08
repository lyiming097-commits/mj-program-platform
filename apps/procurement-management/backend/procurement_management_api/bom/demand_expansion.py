"""Shared input quantities for BOM previews and execution validation."""
from collections import defaultdict
from decimal import Decimal

from ..shared.errors import require

ZERO = Decimal(0)


def production_supply(run):
    from .disposition_services import disposition_source
    from ..production.models import ProductionOrder
    produced, extras = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for order in ProductionOrder.objects.filter(disposition__bom_run_line__run__task_product_id=run.task_product_id,
        disposition__bom_run_line__run__split_key=run.split_key).exclude(status='cancelled').select_related(
            'disposition__bom_run_line__run').defer(
                'disposition__bom_run_line__run__bom_source_snapshot').prefetch_related('lines'):
        key = disposition_source(order.disposition.bom_run_line)
        produced[key] += sum((line.quantity for line in order.lines.all()), ZERO)
        extras[key] += order.disposition.extra_stock_quantity
    return produced, extras


def outsourced_branch(line, by_id):
    seen = set()
    while line:
        require(line.pk not in seen, 'BOM 存在循环父子关系', code='BOM_INVALID', status=409)
        seen.add(line.pk)
        if line.source_type == 'outsource':
            return True
        line = by_id.get(line.parent_line_id)
    return False


def input_quantity(parent, demand, stocks, extras, state, production_extras, by_id):
    from .disposition_services import disposition_source
    key = disposition_source(parent)
    if parent.source_type == 'outsource':
        return max(ZERO, demand-stocks.get(parent.pk, ZERO)) + max(
            extras.get(parent.pk, ZERO), state.get(key, {}).get('plannedExtra', state.get(key, {}).get('extra', ZERO)))
    if parent.source_type == 'make' and outsourced_branch(parent, by_id):
        return demand + max(extras.get(parent.pk, ZERO), production_extras.get(key, ZERO))
    return demand
