"""Read current BOM demand against effective execution across confirmed runs."""
from collections import defaultdict
from ..purchases.source_quantities import SOURCE_PREFETCH
from decimal import Decimal

from ..bom.disposition_services import disposition_source
from ..bom.models import MaterialDisposition
from ..bom.material_requirements import assembly_lines
from ..bom.supply_facts import purchase_supply, reservation_quantity
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..warehouse_sync.reservations.projection import ready_quantity
from ..shared.reading import read_rows

ZERO = Decimal(0)


def _production_amounts(disposition):
    """Keep real output separate from issued work on the same production line."""
    ready, progress = ZERO, ZERO
    for order in disposition.production_drafts.all():
        if order.status == 'cancelled':
            continue
        for line in order.lines.all():
            from ..production.progress import quantities
            _, output, coverage = quantities(line)
            ready += output
            progress += coverage
    return ready, progress


def _coverage_capacities(lines, run, ready, progress, limit, stock_ready=None, outsourced=None):
    """Count preparation terminals once; final assembly still needs whole inputs."""
    def capacity(line, amounts):
        return (min(limit, amounts.get(disposition_source(line), ZERO)*run.product_quantity/line.quantity)
                if line.quantity else limit)

    components = assembly_lines(lines)
    actual = min((capacity(line, ready) for line in components), default=ZERO)
    children = defaultdict(list)
    for line in lines:
        children[line.parent_line_id].append(line)
    pending = [(line, ZERO) for line in components]
    terminals = []
    stock_ready, outsourced = stock_ready or {}, outsourced or {}
    while pending:
        line, inherited = pending.pop()
        covered = max(inherited, capacity(line, progress))
        if line.source_type == 'outsource':
            # A processing order and its actual direct inputs jointly cover
            # planned work. Raw inputs alone cannot complete this branch.
            inputs = children[line.pk]
            supplied = min((capacity(child, ready) for child in inputs), default=ZERO)
            ordered = capacity(line, outsourced)
            stock = capacity(line, stock_ready)
            covered = max(covered, min(limit, stock+min(supplied, ordered)))
        # Final assembly still needs the returned component itself. Outsourcing
        # is one processing branch, not another copy of every supplied input.
        inputs = children[line.pk] if line.source_type == 'make' else []
        if inputs:
            pending.extend((child, covered) for child in inputs)
        else:
            # A whole component's execution covers its inputs, but is never
            # added to them as another batch of the same supply.
            terminals.append(covered)
    return (actual, sum(terminals, ZERO)/len(terminals) if terminals else ZERO,
            min(terminals, default=ZERO))


def material_capacities(product, split_key, limit, *, contract_issue=False):
    """Return actual kit, mean progress and planned kit, in product units.

    A preview cannot replace confirmed demand. Stable disposition identities
    include product, split, BOM path, catalog item, code and unit; matching only
    a code would incorrectly reuse stock at another position or split.
    """
    runs = read_rows(product, "confirmed_runs", product.bom_runs.filter(confirmed_at__isnull=False))
    run = max((row for row in runs if row.split_key == split_key), key=lambda row: row.run_no, default=None)
    if not run:
        return ZERO, ZERO, ZERO
    lines = list(read_rows(run, "completion_lines", run.lines.all()))
    sources = {disposition_source(line): line for line in lines}
    dispositions = list(read_rows(product, "completion_dispositions", MaterialDisposition.objects.filter(
        ledger_id=product.ledger_id, bom_run_line__run__task_product=product,
        bom_run_line__run__split_key=split_key, quantity__gt=0,
        bom_run_line__item_code__in=[line.item_code for line in lines],
    ).select_related('bom_run_line__run').defer('bom_run_line__run__bom_source_snapshot').prefetch_related(
        *SOURCE_PREFETCH, 'purchase_lines__order', 'purchase_lines__allocations', 'purchase_lines__warehouse_feedbacks',
        'production_drafts__lines__workshop_tasks', 'reservations')))
    # Older imports can have legacy source keys. Rebuild the same identity from
    # their actual BOM line, while reservation owners retain their stored key.
    dispositions = [row for row in dispositions if row.bom_run_line.run.split_key == split_key
                    and disposition_source(row.bom_run_line) in sources]
    reservation_keys = {'bom:'+row.source_key for row in dispositions}
    owners = {row.owner_key: row
                for row in read_rows(product, "reservation_owners", WarehouseReservationOwner.objects.filter(
                    ledger_id=product.ledger_id, product=product, split_key=split_key,
                    owner_key__in=reservation_keys))
                if row.split_key == split_key and row.owner_key in reservation_keys}
    ready, progress = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    stock_ready, outsourced = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    stocks, extras, committed, received = (defaultdict(lambda: ZERO) for _ in range(4))
    for disposition in dispositions:
        amount = ZERO
        key = disposition_source(disposition.bom_run_line)
        if disposition.action in {'purchase', 'outsource'}:
            supply, _ = purchase_supply(disposition, product.pk)
            amount = supply['received']
            committed[key] += supply['committed']
            received[key] += min(disposition.quantity, amount)
            extras[key] += supply['extra']
            if disposition.action == 'outsource':
                outsourced[disposition_source(disposition.bom_run_line)] += min(disposition.quantity, supply['ordered'])
        elif disposition.action == 'production':
            amount, production_progress = _production_amounts(disposition)
            if any(order.status != 'cancelled' for order in disposition.production_drafts.all()):
                extras[key] += disposition.extra_stock_quantity
        elif disposition.action == 'reserve':
            owner = owners.get('bom:'+disposition.source_key)
            amount = ready_quantity(owner) if owner else sum((row.quantity for row in disposition.reservations.all()
                if row.status == 'consumed'), ZERO)
            stocks[key] += reservation_quantity(disposition, owner)
            stock_ready[key] += min(disposition.quantity, max(ZERO, amount))
        ready[key] += min(disposition.quantity, max(ZERO, amount))
        progress[key] += min(disposition.quantity, max(ZERO,
            production_progress if disposition.action == 'production' else amount))
    if contract_issue:
        # Only the issue gate may ignore purchased components' physical kit.
        # Manufactured/outsourced components retain actual completion gates.
        from ..bom.material_requirements import BUY
        for line in assembly_lines(lines):
            if line.source_type in BUY:
                ready[disposition_source(line)] = max(ready[disposition_source(line)], line.quantity)
    if any(line.source_type == 'outsource' for line in lines):
        from .preparation_supply import deduplicate_arrivals
        deduplicate_arrivals(lines, stocks, extras, committed, received, ready, progress, stock_ready)
    return _coverage_capacities(lines, run, ready, progress, limit, stock_ready, outsourced)
