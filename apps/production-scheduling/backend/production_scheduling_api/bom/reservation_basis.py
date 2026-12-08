"""Match formal holds to unchanged material demand across confirmed BOM runs.

The run signature also includes live stock and task state. It changes during
incremental confirmation even when a previously reserved input stays identical.
Keep the warehouse owner's signature intact; compare confirmed execution inputs
instead of discarding its physical hold or rewriting its audit identity.
"""
from .models import BomRun
from .disposition_services import disposition_source


def _run_identity(run):
    return (run.ledger_id, run.task_product_id, run.split_key, run.product_quantity,
        run.source_product_archive_id, run.source_product_code)


class ReservationBasis:
    def __init__(self, run):
        self.run = run
        self._runs = {run.source_signature: run}
        self._lines = {}

    def _index(self, run):
        if run.pk not in self._lines:
            # The reverse manager already binds every line to this run. Joining
            # it again duplicates the complete source snapshot for every line.
            rows = list(run.lines.all())
            self._lines[run.pk] = ({row.pk: row for row in rows},
                {disposition_source(row): row for row in rows})
        return self._lines[run.pk]

    def _chain(self, line):
        by_id, _ = self._index(line.run)
        result, seen = [], set()
        while line:
            if line.pk in seen:
                return None
            seen.add(line.pk)
            result.append((line.item_id, line.item_code, line.unit, line.model,
                line.source_level_path, line.source_type, line.quantity))
            if line.parent_line_id and line.parent_line_id not in by_id:
                return None
            line = by_id.get(line.parent_line_id)
        return tuple(result)

    def equivalent(self, previous, current):
        if not previous.run.confirmed_at or not current.run.confirmed_at:
            return False
        if _run_identity(previous.run) != _run_identity(current.run):
            return False
        before, after = self._chain(previous), self._chain(current)
        return before is not None and before == after

    def matches(self, owner, line):
        if not owner or line.run_id != self.run.pk or not self.run.confirmed_at:
            return False
        if (owner.ledger_id != self.run.ledger_id or owner.product_id != self.run.task_product_id
                or owner.task_id != self.run.task_product.task_id or owner.split_key != self.run.split_key
                or owner.owner_key != 'bom:' + disposition_source(line)):
            return False
        if owner.source_signature == self.run.source_signature:
            return True
        if owner.source_signature not in self._runs:
            self._runs[owner.source_signature] = BomRun.objects.filter(
                ledger_id=self.run.ledger_id, task_product_id=self.run.task_product_id,
                split_key=self.run.split_key, source_signature=owner.source_signature,
                confirmed_at__isnull=False, run_no__lte=self.run.run_no).defer(
                    'bom_source_snapshot').order_by('-run_no').first()
        previous_run = self._runs[owner.source_signature]
        if not previous_run:
            return False
        _, by_source = self._index(previous_run)
        previous = by_source.get(disposition_source(line))
        return previous is not None and self.equivalent(previous, line)
