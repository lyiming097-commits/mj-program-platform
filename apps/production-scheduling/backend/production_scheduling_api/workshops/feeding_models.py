"""Frozen BOM consumption plans and durable publications for actual issued tasks."""
from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, ref, stock_quantity


class ProductionFeedingPlan(LedgerRecord):
    owner = ref('WarehouseReservationOwner', related_name='feeding_plans')
    bom_line = ref('BomRunLine')
    workshop = ref('Workshop')
    production_scope = models.CharField(max_length=100)
    material_quantity = stock_quantity()
    production_quantity = stock_quantity()
    source_signature = models.CharField(max_length=128)
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_feeding_plans'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['owner', 'production_scope', 'workshop'], name='feeding_plan_owner_scope'),
            models.CheckConstraint(condition=Q(material_quantity__gt=0, production_quantity__gt=0), name='feeding_plan_positive'),
        ]


class ProductionFeedingTaskLine(LedgerRecord):
    plan = ref('ProductionFeedingPlan', related_name='task_lines')
    task = ref('WorkshopTask', related_name='feeding_lines')
    quantity = stock_quantity()

    class Meta(LedgerRecord.Meta):
        db_table = 'production_feeding_task_lines'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['plan', 'task'], name='feeding_task_plan_unique'),
            models.CheckConstraint(condition=Q(quantity__gte=0), name='feeding_task_line_positive'),
        ]


class ProductionFeedingPublication(LedgerRecord):
    task = ref('WorkshopTask', related_name='feeding_publications')
    company_id = models.CharField(max_length=64)
    source_snapshot = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='pending')
    error = models.TextField(blank=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_feeding_publications'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['task'], name='feeding_publication_task')]
