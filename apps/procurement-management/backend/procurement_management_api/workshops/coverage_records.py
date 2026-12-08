"""Append-only issue/replacement evidence; frozen issue dates never change here."""
from decimal import Decimal

from ..audit.services import log
from .feeding_models import ProductionIssueCoverage

ZERO = Decimal(0)


def identity(source):
    return source['kind'] + ':' + str(source.get('allocationId') or source.get('ownerId'))


def record(ctx, feeding, sources, *, replacement=''):
    for source in sources:
        ProductionIssueCoverage.objects.create(ledger_id=feeding.ledger_id, feeding_line=feeding,
            source_kind=source['kind'], quantity=source['quantity'], source_key=identity(source),
            revision=feeding.coverage_revision, allocation_id=source.get('allocationId'),
            contract_id=source.get('contractId'), reservation_owner_id=source.get('ownerId'),
            snapshot={**source, 'replacement': replacement, 'originalIssue':feeding.issue_snapshot, 'operatorUserId': ctx.user_id,
                'actorUserId': ctx.actor_user_id}, created_by_user_id=ctx.user_id)


def reconcile(ctx, product, split_key='', *, reason):
    """Called with the ledger lock after confirmed warehouse facts. External
    shortages remain visible risks, never a fabricated replacement or stock.
    """
    from .feeding_services import _confirmed_run
    from .contract_coverage import active_lines, budget, contract_sources, eligible
    if not eligible(product):
        return
    run = _confirmed_run(product, split_key)
    if not run:
        return
    for material in run.lines.all():
        rows = sorted(active_lines(material), key=lambda row: (row.task.issued_at, str(row.pk)))
        planned = [row for row in rows if row.issue_snapshot.get('coverageSignature')]
        if not planned:
            continue
        pool = budget(material)
        held = max(ZERO, pool['physical'] - sum((row.quantity for row in rows if row not in planned), ZERO))
        contracts = contract_sources(material)
        changes, shortage = [], False
        for row in planned:
            remaining, sources = row.quantity, []
            stock = min(held, remaining)
            if stock:
                sources.append({'kind':'reservation', 'ownerId':pool['ownerId'], 'quantity':str(stock)})
                held -= stock
                remaining -= stock
            for source in contracts:
                amount = min(remaining, Decimal(source['quantity']))
                if amount:
                    sources.append({**source, 'kind':'contract', 'quantity':str(amount)})
                    source['quantity'] = str(Decimal(source['quantity']) - amount)
                    remaining -= amount
            shortage = shortage or remaining > 0
            changes.append((row, sources))
        if shortage:
            continue
        for row, sources in changes:
            before = {evidence.source_key: evidence.quantity for evidence in row.issue_coverages.filter(revision=row.coverage_revision)}
            after = {identity(source): Decimal(source['quantity']) for source in sources}
            if before == after:
                continue
            row.coverage_revision += 1
            row.save(update_fields=['coverage_revision'])
            record(ctx, row, sources, replacement=reason)
            log(ctx, row.task, 'replace_production_issue_coverage', {
                'feedingLineId':str(row.pk), 'revision':row.coverage_revision,
                'reason':reason, 'before':before, 'after':after})
