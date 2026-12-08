"""Supply boundaries and effective commitments, identified across BOM revisions."""
from collections import defaultdict
from ..purchases.source_quantities import SOURCE_PREFETCH
from decimal import Decimal

from ..shared.errors import require
from .supply_facts import historical_quantity, purchase_supply, reservation_quantity, receipt_stock_overlap

ZERO = Decimal(0)
BUY = {'buy', 'purchase'}


def execution_lines(lines, source_types):
    """Only a bought whole component hides its descendants; outsourcing needs inputs."""
    by_id = {line.pk: line for line in lines}
    result = []
    for line in lines:
        if line.source_type not in source_types:
            continue
        parent, seen = by_id.get(line.parent_line_id), {line.pk}
        while parent:
            require(parent.pk not in seen, 'BOM 存在循环父子关系', code='BOM_INVALID', status=409)
            seen.add(parent.pk)
            if parent.source_type in BUY:
                break
            parent = by_id.get(parent.parent_line_id)
        if parent is None:
            result.append(line)
    return result


def supply_dispositions(run):
    from .models import MaterialDisposition
    return list(MaterialDisposition.objects.filter(
        bom_run_line__run__task_product_id=run.task_product_id,
        bom_run_line__run__split_key=run.split_key,
    ).select_related('bom_run_line__run').defer('bom_run_line__run__bom_source_snapshot',
        'bom_run_line__source_snapshot', 'bom_run_line__stock_snapshot').prefetch_related(*SOURCE_PREFETCH, 'purchase_lines__order',
        'purchase_lines__allocations', 'purchase_lines__warehouse_feedbacks', 'reservations',
        'production_drafts__lines', 'transfers'))


def outsourcing_state(run, *, dispositions=None):
    """Receipts fulfil a commitment; they are never another commitment on top."""
    from .disposition_services import disposition_source
    from ..warehouse_sync.reservations.models import WarehouseReservationOwner
    dispositions = supply_dispositions(run) if dispositions is None else dispositions
    owners = {row.owner_key: row for row in WarehouseReservationOwner.objects.filter(
        product_id=run.task_product_id, split_key=run.split_key, owner_key__startswith='bom:')}
    result = defaultdict(lambda: {'committed': ZERO, 'extra': ZERO, 'reserved': ZERO, 'actions': {}})
    evidence = []
    for disposition in dispositions:
        key = disposition_source(disposition.bom_run_line)
        state = result[key]
        state.update(itemCode=disposition.bom_run_line.item_code, unit=disposition.bom_run_line.unit,
            originalDemand=disposition.bom_run_line.quantity)
        owner = owners.get('bom:' + disposition.source_key)
        if disposition.action in {'purchase', 'outsource'}:
            supply, facts = purchase_supply(disposition, run.task_product_id, with_evidence=True)
            state['committed'] += supply['committed']
            state['extra'] += supply['extra']
            if disposition.action == 'outsource':
                pending_extra = sum((row.extra_quantity-row.ordered_extra_quantity for row in disposition.pre_purchases.all() if row.status == 'active'), ZERO)
                state['plannedExtra'] = state.get('plannedExtra', ZERO) + pending_extra + supply['extra']
            state['received'] = state.get('received', ZERO) + supply['received']
            evidence.extend(facts)
        elif disposition.action == 'reserve':
            state['reserved'] += reservation_quantity(disposition, owner)
        state['actions'][disposition.action] = state['actions'].get(disposition.action, ZERO) + historical_quantity(disposition, owner)
        evidence.append((str(disposition.pk), str(disposition.row_version), disposition.action,
            str(disposition.quantity), str(disposition.extra_stock_quantity)))
    return result, sorted(evidence, key=str)


def arranged_quantity(amounts, state, *, demand=None):
    """An arrival hold may fulfil its contract on the same stable demand source."""
    total = sum(amounts.values(), ZERO)
    purchased = amounts.get('purchase', ZERO) + amounts.get('outsource', ZERO)
    stock = amounts.get('reserve', ZERO)
    return total-receipt_stock_overlap(purchased, stock, state.get('received', ZERO),
        max(state.get('originalDemand', ZERO) if demand is None else demand, purchased, stock))


def validate_effective_demand(run, lines, items, limits, *, preserve=(), states=None):
    """Check historical child plans against net demand without retiring them."""
    from .disposition_services import disposition_source
    by_source = {disposition_source(line): line for line in lines.values()}
    incoming = {(disposition_source(lines[str(row['runLineId'])]), row['action']): row for row in items}
    replaced = {key for key, _ in incoming}
    amounts = defaultdict(dict)
    if states is None:
        states, _ = outsourcing_state(run)
    for key, state in states.items():
        if key not in by_source:
            if any(line.source_type == 'outsource' for line in lines.values()):
                quantity = arranged_quantity({action: value for action, value in state['actions'].items()
                    if action not in {'hold', 'exception'}}, state)
                require(not quantity, f"{state['itemCode']} / {state['unit']} 已安排 {quantity}，当前允许 0；BOM 已移除此项，请先核对原计划",
                    code='MATERIAL_PLAN_EXCEEDED', status=409)
            continue
        line, parent, affected = by_source[key], by_source[key], False
        while parent:
            affected |= parent.source_type == 'outsource'
            parent = lines.get(str(parent.parent_line_id))
        if affected:
            historical = arranged_quantity({action: value for action, value in state['actions'].items()
                if action not in {'hold', 'exception'}}, state, demand=limits[line.pk])
            require(historical <= limits[line.pk],
                f'{line.item_code} / {line.unit} 已安排 {historical}，当前允许 {limits[line.pk]}；请先核对原用料或合同计划',
                code='MATERIAL_PLAN_EXCEEDED', status=409)
        for action, quantity in state['actions'].items():
            if action not in {'hold', 'exception'} and (key, action) not in incoming and (key not in replaced or (key, action) in preserve):
                amounts[key][action] = quantity
    for (key, action), row in incoming.items():
        if action not in {'hold', 'exception'}:
            amounts[key][action] = row['quantity']
    for key, actions in amounts.items():
        line = by_source[key]
        quantity = arranged_quantity(actions, states.get(key, {}), demand=limits[line.pk])
        # This check concerns only the customer-supplied outsourcing subtree.
        parent, affected = line, False
        while parent:
            affected |= parent.source_type == 'outsource'
            parent = lines.get(str(parent.parent_line_id))
        if affected:
            require(quantity <= limits[line.pk],
                f'{line.item_code} / {line.unit} 已安排 {quantity}，当前允许 {limits[line.pk]}；请先核对原用料或合同计划',
                code='MATERIAL_PLAN_EXCEEDED', status=409)
