"""Read-only historical manual-output projection."""
from ..shared.serializers import record
from .progress import quantities


def detail(order):
    """Manual registration does not need routes, schedules or feeding candidates."""
    return {**record(order), 'lines': [
        {**record(line), 'completedQuantity': str(quantities(line)[0])}
        for line in order.lines.prefetch_related('workshop_tasks')]}
