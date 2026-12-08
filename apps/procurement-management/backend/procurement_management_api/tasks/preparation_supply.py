"""Net input quotas from already loaded execution facts, with no database reads."""
from decimal import Decimal, ROUND_UP, localcontext

from ..bom.disposition_services import disposition_source
from ..bom.demand_expansion import input_quantity
from ..bom.supply_facts import receipt_stock_overlap
from ..shared.errors import require

ZERO, STEP = Decimal(0), Decimal('0.000001')


def deduplicate_arrivals(lines, stocks, extras, committed, received, ready, progress, stock_ready):
    by_id = {line.pk: line for line in lines}
    stock_by_line = {line.pk: stocks.get(disposition_source(line), ZERO) for line in lines}
    state = {key: {'extra': value} for key, value in extras.items()}
    demands, visiting = {}, set()

    def calculate(line):
        if line.pk in demands:
            return demands[line.pk]
        require(line.pk not in visiting, 'BOM 存在循环父子关系', code='BOM_INVALID', status=409)
        visiting.add(line.pk)
        parent = by_id.get(line.parent_line_id)
        if parent and parent.quantity:
            quantity = input_quantity(parent, calculate(parent), stock_by_line, {}, state, extras, by_id)
            quantity *= line.quantity / parent.quantity
        else:
            quantity = line.quantity
        demands[line.pk] = quantity.quantize(STEP, rounding=ROUND_UP)
        visiting.remove(line.pk)
        return demands[line.pk]

    with localcontext() as context:
        context.prec = 64
        for line in lines:
            key = disposition_source(line)
            overlap = receipt_stock_overlap(committed[key], stock_ready[key], received[key], calculate(line))
            ready[key] -= overlap
            progress[key] -= overlap
            stock_ready[key] -= overlap
