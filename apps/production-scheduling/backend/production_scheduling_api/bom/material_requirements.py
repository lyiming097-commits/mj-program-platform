"""Consume frozen source demand. Upstream BOM expansion belongs to its source App."""
from decimal import Decimal
from ..shared.errors import require


def planned_quantities(run):
    require(run.confirmed_at and not run.missing_bom, '生产用料依据尚未确认', status=409)
    return {line.pk: line.quantity for line in run.lines.all()}


def assembly_lines(lines):
    roots = [line for line in lines if not line.parent_line_id]
    if len(roots) == 1 and roots[0].item_id == roots[0].run.task_product.item_id:
        return [line for line in lines if line.parent_line_id == roots[0].pk]
    ids = {line.pk for line in lines}
    return [line for line in lines if line.parent_line_id not in ids]


def production_inputs(order):
    from .disposition_services import disposition_source
    from ..workshops.feeding_services import _confirmed_run
    if not order.disposition_id:
        return None, None, []
    original = order.disposition.bom_run_line
    run = _confirmed_run(original.run.task_product, original.run.split_key)
    if not run or run.missing_bom:
        return run, None, []
    lines = list(run.lines.order_by('line_no'))
    source = next((line for line in lines if disposition_source(line) == disposition_source(original)), None)
    if not source or source.source_type != 'make' or source.quantity <= Decimal(0):
        return run, None, []
    return run, source, [line for line in lines if line.parent_line_id == source.pk]
