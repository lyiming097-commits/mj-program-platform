"""Shared material routes and the immutable steps issued to a workshop."""
from django.db import models
from django.db.models import Q
from uuid import uuid4
from ..shared.models import Record, LedgerRecord, ref


def hours():
    return models.DecimalField(max_digits=22, decimal_places=6, null=True)


def new_process_code():
    return uuid4().hex


class ProcessDefinition(Record):
    code = models.CharField(max_length=32, unique=True, default=new_process_code, editable=False)
    name = models.CharField(max_length=100)
    workshop = ref('Workshop', related_name='process_definitions')
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = 'process_definitions'
        constraints = [models.UniqueConstraint(fields=['workshop', 'name'], name='process_definition_workshop_name')]


class MaterialProcessRoute(Record):
    item = models.OneToOneField('production_scheduling_api.Item', on_delete=models.PROTECT, related_name='process_route')
    unit = models.CharField(max_length=32)
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = 'material_process_routes'


class MaterialProcessStep(Record):
    route = ref('MaterialProcessRoute', related_name='steps')
    position = models.PositiveIntegerField()
    process_code = models.CharField(max_length=32)
    timed_work_hours = hours()
    piece_work_hours = hours()

    class Meta(Record.Meta):
        db_table = 'material_process_steps'
        ordering = ['position', 'id']
        constraints = [
            models.UniqueConstraint(fields=['route', 'position'], name='material_process_position'),
            models.CheckConstraint(condition=Q(timed_work_hours__isnull=True) | Q(timed_work_hours__gt=0), name='material_process_timed_positive'),
            models.CheckConstraint(condition=Q(piece_work_hours__isnull=True) | Q(piece_work_hours__gt=0), name='material_process_piece_positive'),
        ]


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
