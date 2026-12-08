"""One output quantity, regardless of manual or detailed production reporting."""
from decimal import Decimal

ZERO = Decimal(0)


def quantities(line, tasks=None):
    order = line.order
    if order.status == 'cancelled':
        return ZERO, ZERO, ZERO
    if order.progress_authority != 'local':
        return (line.completed_quantity,) * 3
    tasks = [task for task in (line.workshop_tasks.all() if tasks is None else tasks)
             if task.status != 'cancelled']
    manual = line.manual_completed_quantity
    completed = max(manual, min((task.completed_quantity for task in tasks), default=ZERO))
    ready = max(manual, min((task.handed_quantity for task in tasks), default=ZERO))
    issued = min((task.quantity for task in tasks), default=ZERO) if order.status != 'draft' else ZERO
    return (min(line.quantity, completed), min(line.quantity, ready),
            min(line.quantity, max(ready, issued)))
