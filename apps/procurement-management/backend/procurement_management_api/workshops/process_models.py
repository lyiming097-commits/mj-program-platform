"""Immutable historical steps issued to a workshop."""
from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ref


def hours():
    return models.DecimalField(max_digits=22, decimal_places=6, null=True)


class WorkshopExecutionStep(LedgerRecord):
    task = ref('WorkshopTask', related_name='execution_steps')
    position = models.PositiveIntegerField()
    route_position = models.PositiveIntegerField()
    process_code = models.CharField(max_length=32)
    name = models.CharField(max_length=100)
    unit_hours = hours()
    hours_source = models.CharField(max_length=32, default='missing')
    estimate_hours = hours()
    estimate_cycle = models.PositiveIntegerField(default=1)
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'workshop_execution_steps'
        ordering = ['position', 'id']
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['task', 'id'], name='workshop_step_task_pk'),
            models.UniqueConstraint(fields=['task', 'position'], name='workshop_step_position'),
            models.CheckConstraint(condition=Q(unit_hours__isnull=True) | Q(unit_hours__gt=0), name='workshop_step_hours_positive'),
            models.CheckConstraint(condition=Q(estimate_hours__isnull=True) | Q(estimate_hours__gt=0), name='workshop_step_estimate_positive'),
        ]
