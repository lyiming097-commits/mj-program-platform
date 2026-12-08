"""Scheduling status comes from task dates and production facts."""
from django.db.models import Exists, OuterRef, Q
from .models import WorkshopTask


def schedule_state(task):
    start, end = (task.plan_details.get(key) for key in ('plannedStart', 'plannedEnd'))
    return 'full' if start and end else 'partial' if start or end else 'none'


def with_order_gate(query):
    missing = Q()
    for key in ('plannedStart', 'plannedEnd'):
        field = 'plan_details__' + key
        missing |= Q(**{field + '__isnull': True}) | Q(**{field: None}) | Q(**{field: ''})
    incomplete = WorkshopTask.objects.filter(procurement_task_id=OuterRef('procurement_task_id'),
        workshop_id=OuterRef('workshop_id')).exclude(status__in=('done', 'handed_off', 'cancelled')).filter(missing)
    return query.annotate(order_incomplete=Exists(incomplete))


def project_order(tasks):
    states = [schedule_state(task) for task in tasks]
    full = all(state == 'full' or task.status in ('done', 'handed_off') for task, state in zip(tasks, states))
    finishes = [task.plan_details.get('plannedEnd') for task in tasks]
    return {'orderScheduleState': 'full' if full else 'partial' if any(state != 'none' for state in states) else 'none',
        'orderEstimatedFinish': max(finishes) if finishes and all(finishes) and full else None}


def order_schedule(task):
    tasks = list(WorkshopTask.objects.filter(procurement_task_id=task.procurement_task_id,
        workshop_id=task.workshop_id).exclude(status='cancelled'))
    return project_order(tasks)
