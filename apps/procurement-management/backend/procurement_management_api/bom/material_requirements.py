"""BOM execution boundaries and material demand, including planned extra output."""
from decimal import Decimal, ROUND_UP, localcontext

ZERO, STEP = Decimal(0), Decimal('0.000001')
BUY = {'buy', 'purchase'}


def purchase_lines(lines):
    from .supply_rules import execution_lines
    return execution_lines(lines, BUY)


def assembly_lines(lines):
    """Use complete components for final kitting, never their raw inputs again."""
    by_id = {line.pk: line for line in lines}
    roots = [line for line in lines if not line.parent_line_id]
    if len(roots) == 1 and roots[0].item_id == roots[0].run.task_product.item_id:
        children = [line for line in lines if line.parent_line_id == roots[0].pk]
        if children:
            return children
    return [line for line in lines if line.parent_line_id not in by_id]


def planned_quantities(run, product_quantity=None, *, stock_quantities=None, extra_quantities=None,
                       lines=None, state=None, production=None):
    from .disposition_services import disposition_source
    from .demand_expansion import input_quantity, outsourced_branch, production_supply
    lines = list(run.lines.order_by('line_no')) if lines is None else lines
    by_id = {line.pk: line for line in lines}
    from .supply_rules import outsourcing_state
    if state is None:
        state, _ = outsourcing_state(run) if any(line.source_type == 'outsource' for line in lines) else ({}, [])
    stocks = stock_quantities if stock_quantities is not None else {
        line.pk: state.get(disposition_source(line), {}).get('reserved', ZERO) for line in lines}
    extras = extra_quantities or {}
    produced, production_extras = production_supply(run) if production is None else production
    quantities, visiting = {}, set()
    with localcontext() as context:
        context.prec = 64
        def calculate(line):
            if line.pk in quantities:
                return quantities[line.pk]
            from ..shared.errors import require
            require(line.pk not in visiting, 'BOM 存在循环父子关系，请先修正用料结构', code='BOM_INVALID', status=409)
            visiting.add(line.pk)
            parent = by_id.get(line.parent_line_id)
            parent_quantity = calculate(parent) if parent else ZERO
            if parent:
                parent_quantity = input_quantity(parent, parent_quantity, stocks, extras, state, production_extras, by_id)
            demand = (parent_quantity * line.quantity / parent.quantity if parent and parent.quantity
                else line.quantity * (product_quantity or run.product_quantity) / run.product_quantity)
            if not outsourced_branch(line, by_id):
                demand = max(demand, produced[disposition_source(line)])
            require(demand <= Decimal('9999999999999999.999999'), '生产用料需求超过存储上限，请拆分任务', status=409)
            # Round material demand up so fractional output never understates inputs.
            quantities[line.pk] = demand.quantize(STEP, rounding=ROUND_UP)
            visiting.remove(line.pk)
            return quantities[line.pk]
        for line in lines:
            calculate(line)
    return quantities


def production_inputs(order):
    """Return a valid self-made source and its direct inputs, which may be empty."""
    from .disposition_services import disposition_source
    from ..workshops.feeding_services import _confirmed_run
    if not order.disposition_id:
        return None, None, []
    original = order.disposition.bom_run_line
    run = _confirmed_run(original.run.task_product, original.run.split_key)
    if not run or run.missing_bom:
        return run, None, []
    from ..production.read_scope import read_once
    lines = read_once(('production-input-lines', run.pk), lambda: list(run.lines.order_by('line_no')))
    source = next((line for line in lines if disposition_source(line) == disposition_source(original)), None)
    if not source or source.source_type != 'make' or source.quantity <= 0:
        return run, None, []
    inputs = [line for line in lines if line.parent_line_id == source.pk]
    return run, source, inputs
