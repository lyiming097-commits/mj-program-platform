"""Read-only execution statistics and historical plan dates; scheduling is retired."""
from datetime import date, datetime, time
from decimal import Decimal
from django.utils import timezone


def unit_hours(task):
    if task.scheduling_mode == 'operation':
        steps = [step for step in task.execution_steps.all() if step.position >= task.rework_start]
        values = [step.unit_hours or (step.estimate_hours if step.estimate_cycle == task.cycle else None)
            for step in steps]
        if not steps or any(value is None for value in values):
            return None, 'missing'
        origin = 'estimate' if any(step.unit_hours is None for step in steps) else 'standard'
        return sum(values, Decimal(0)), origin
    return None, 'missing'


def plan_time(task, key):
    value = task.plan_details.get(key)
    if not value:
        return None
    clock = time.min if key == 'plannedStart' else time.max
    return timezone.make_aware(datetime.combine(date.fromisoformat(value), clock)).isoformat()


def statistics(task):
    hours, origin = unit_hours(task)
    total = task.quantity * hours if hours else None
    reports = [x for x in task.reports.all() if x.cycle == task.cycle]
    actual_start = min((x.occurred_at or x.created_at for x in reports), default=None)
    actual_end = max((x.occurred_at or x.created_at for x in reports), default=None) if task.status in ('done', 'handed_off') else None
    return {'unitHours': str(hours) if hours else None, 'hoursSource': origin,
        'totalHours': str(total) if total else None,
        'processingDays': str(total / task.workshop.daily_hours) if total else None,
        'otherProcessDays': str(task.workshop.continuation_days) if task.workshop.code != 'assembly' else '0',
        'plannedStart': plan_time(task, 'plannedStart'), 'plannedEnd': plan_time(task, 'plannedEnd'),
        'actualStart': actual_start.isoformat() if actual_start else None,
        'actualEnd': actual_end.isoformat() if actual_end else None,
        'actualDays': str(Decimal(str((actual_end - actual_start).total_seconds())) / 86400) if actual_end and actual_start else None}




