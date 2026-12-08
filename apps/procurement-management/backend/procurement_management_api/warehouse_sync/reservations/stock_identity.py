"""Resolve persisted stock registrations to the original reservation owner keys."""
from ...tasks.models import TaskFlowCommand


def registration_keys(rows, *, commands=None):
    rows = [row for row in rows if row.action == 'stock']
    if not rows:
        return {}
    commands = {row.result.get('id'): row for row in (commands if commands is not None else TaskFlowCommand.objects.filter(
        task_id__in={row.task_id for row in rows}, result__id__in=[str(row.pk) for row in rows]))}
    result = {}
    for row in rows:
        command = commands.get(str(row.pk))
        result[row.pk] = ('stock:' + str(command.operation_id) if command
            and command.task_id == row.task_id and command.result.get('recordId') == str(row.node_record_id)
            else 'stock:legacy:' + str(row.pk))
    return result
