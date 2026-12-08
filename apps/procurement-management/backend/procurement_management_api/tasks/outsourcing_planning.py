"""Plan whole outsourced stock before expanding customer-supplied input demand."""
from decimal import Decimal, ROUND_DOWN, ROUND_UP, localcontext
from dataclasses import dataclass

from ..bom.disposition_services import disposition_source
from ..bom.supply_rules import BUY, execution_lines, outsourcing_state, supply_dispositions
from ..bom.demand_expansion import input_quantity, outsourced_branch, production_supply
from ..inventory.models import WarehouseInventoryFact, InventoryReservation
from ..inventory.queries import available
from ..inventory.warehouse_plans import planned_by_fact
from ..shared.errors import require
from ..shared.services import signature
from ..warehouse_sync.reservations.credits import held_for

ZERO, STEP = Decimal(0), Decimal('0.000001')


def has_outsourcing(run):
    return run.lines.filter(source_type='outsource').exists()


def planning_lines(run, *, lines=None):
    lines = list(run.lines.order_by('line_no')) if lines is None else lines
    return execution_lines(lines, BUY | {'outsource'})


@dataclass
class PlanningBasis:
    """One calculation's facts, discarded before the next transaction/validation."""
    lines: list
    eligible: list
    base: dict
    state: dict
    evidence: list
    snapshots: list
    old_reservations: list
    plans: dict
    produced: dict
    production_extras: dict
    dispositions: list


def planning_basis(run, quantity, read, *, lines=None):
    from .parts_planning import inventory_plan as stock_inventory
    from ..bom.material_requirements import planned_quantities
    lines = list(run.lines.order_by('line_no')) if lines is None else lines
    eligible = planning_lines(run, lines=lines)
    dispositions = supply_dispositions(run)
    state, evidence = outsourcing_state(run, dispositions=dispositions)
    produced, production_extras = production_supply(run)
    demands = planned_quantities(run, quantity, lines=lines, state=state,
                                production=(produced, production_extras))
    snapshots = list(WarehouseInventoryFact.objects.filter(pk__in=read['factIds'],
        item_id__in=[line.item_id for line in eligible], is_current=True,
        warehouse_external_id__in=read['warehouseIds']).order_by('warehouse_external_id', 'pk'))
    plans = planned_by_fact([stock.pk for stock in snapshots])
    base = stock_inventory(run, quantity, read, lines=eligible, demands=demands,
                           stocks=snapshots, plans=plans)
    old = list(InventoryReservation.objects.filter(disposition__source_key__in=[disposition_source(line)
        for line in eligible], status='planned', warehouse_reservation__isnull=True).select_related('disposition'))
    return PlanningBasis(lines, eligible, base, state, evidence, snapshots, old, plans,
                         produced, production_extras, dispositions)


def inventory_plan(run, quantity, read, *, scope='parts', selected=None, extras=None, basis=None):
    basis = planning_basis(run, quantity, read) if basis is None else basis
    lines, eligible = basis.lines, basis.eligible
    # The all-material declaration and selected allocation must not mutate each other.
    base = {**basis.base, 'rows': [dict(row) for row in basis.base['rows']]}
    state, evidence = basis.state, basis.evidence
    by_id = {line.pk: line for line in lines}
    values = {row['lineId']: row for row in base['rows']}
    included = {line.pk for line in eligible if scope == 'parts' or line.source_type == 'outsource'}
    if selected is not None:
        included = set()
        for key in selected:
            parent = by_id.get(key)
            if parent and (scope == 'parts' or parent.source_type == 'outsource'):
                included.add(parent.pk)
            while parent:
                if parent.source_type == 'outsource':
                    included.add(parent.pk)
                parent = by_id.get(parent.parent_line_id)
    snapshots = basis.snapshots
    included_sources = {disposition_source(by_id[key]) for key in included}
    old = [row for row in basis.old_reservations if row.disposition.source_key in included_sources]
    executed = set(read.get('executedOwnerKeys', []))
    owners = {'bom:' + disposition_source(by_id[key]) for key in included} - executed
    budgets = {stock.pk: max(ZERO, available(stock)-basis.plans.get(stock.pk, ZERO)+held_for(read, owners, stock)
        +sum((row.quantity for row in old if row.warehouse_fact_id == stock.pk), ZERO)).quantize(STEP, rounding=ROUND_DOWN)
        for stock in snapshots}
    stocks = {line.pk: state.get(disposition_source(line), {}).get('reserved', ZERO) for line in lines}
    allocations, demands, visiting = {}, {}, set()
    extras = extras or {}
    produced, production_extras = basis.produced, basis.production_extras

    def calculate(line):
        if line.pk in demands:
            return
        require(line.pk not in visiting, 'BOM 存在循环父子关系', code='BOM_INVALID', status=409)
        visiting.add(line.pk)
        parent = by_id.get(line.parent_line_id)
        if parent:
            calculate(parent)
        # Parent stocks have already been assigned. Existing extra work remains
        # an input requirement even when the sales quantity is covered by stock.
        with localcontext() as context:
            context.prec = 64
            if parent and parent.quantity:
                inputs = demands[parent.pk]
                inputs = input_quantity(parent, inputs, stocks, extras, state, production_extras, by_id)
                demand = inputs * line.quantity / parent.quantity
            else:
                demand = line.quantity * quantity / run.product_quantity
            if not outsourced_branch(line, by_id):
                demand = max(demand, produced[disposition_source(line)])
            require(demand <= Decimal('9999999999999999.999999'), '生产用料需求超过存储上限，请拆分任务', status=409)
            demand = demand.quantize(STEP, rounding=ROUND_UP)
        demands[line.pk] = demand
        value = values.get(str(line.pk))
        if value:
            current = state.get(disposition_source(line), {})
            committed = current.get('committed', ZERO) if line.source_type == 'outsource' else ZERO
            remaining = max(ZERO, demand-committed)
            assigned = []
            if line.pk in included and 'bom:' + disposition_source(line) not in executed:
                for stock in snapshots:
                    if stock.item_id != line.item_id:
                        continue
                    take = min(remaining, budgets[stock.pk])
                    if take:
                        assigned.append({'snapshotId': str(stock.pk), 'quantity': take})
                        budgets[stock.pk] -= take
                        remaining -= take
                stocks[line.pk] = max(ZERO, demand-committed-remaining)
            else:
                remaining = max(ZERO, remaining-stocks.get(line.pk, ZERO))
            allocations[line.pk] = assigned
            value.update(quantity=str(demand), committedQuantity=str(committed),
                reservedQuantity=str(current.get('reserved', ZERO)), extraCommittedQuantity=str(current.get('extra', ZERO)),
                fixedStockQuantity=str(current.get('reserved', ZERO)) if 'bom:' + disposition_source(line) in executed else '0',
                suggestedStockQuantity=str(stocks.get(line.pk, ZERO)),
                suggestedOutsourceQuantity=str(remaining) if line.source_type == 'outsource' else '0',
                sourceType=line.source_type, parentLineId=str(line.parent_line_id) if line.parent_line_id else None)
        visiting.remove(line.pk)

    for line in lines:
        calculate(line)
    base.update(planningScope=scope, demands={str(key): str(value) for key, value in demands.items()},
        signature=signature({'inventory': base['signature'], 'scope': scope, 'quantity': str(quantity),
            'bom': run.source_signature, 'commitments': evidence}))
    return base, allocations, stocks, demands
