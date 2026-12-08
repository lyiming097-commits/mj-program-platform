"""Frozen BOM consumption plans and durable publications for actual issued tasks."""
from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, ref, stock_quantity


class ProductionFeedingPlan(LedgerRecord):
    owner = ref('WarehouseReservationOwner', null=True, related_name='feeding_plans')
    bom_line = ref('BomRunLine')
    workshop = ref('Workshop')
    production_scope = models.CharField(max_length=100)
    material_quantity = stock_quantity()
    production_quantity = stock_quantity()
    source_signature = models.CharField(max_length=128)
    source_snapshot = models.JSONField(default=dict)
    company_id = models.CharField(max_length=64, blank=True, default='')
    source_key = models.CharField(max_length=160, blank=True, default='')
    coverage_mode = models.CharField(max_length=16, default='legacy')

    class Meta(LedgerRecord.Meta):
        db_table = 'production_feeding_plans'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['owner', 'production_scope', 'workshop'], name='feeding_plan_owner_scope'),
            models.UniqueConstraint(fields=['ledger', 'source_key', 'production_scope', 'workshop'],
                condition=~Q(source_key=''), name='feeding_plan_source_scope'),
            models.CheckConstraint(condition=Q(material_quantity__gt=0, production_quantity__gt=0), name='feeding_plan_positive'),
        ]


class ProductionFeedingTaskLine(LedgerRecord):
    plan = ref('ProductionFeedingPlan', related_name='task_lines')
    task = ref('WorkshopTask', related_name='feeding_lines')
    quantity = stock_quantity()
    arrival_date = models.DateField(null=True)
    issue_snapshot = models.JSONField(default=dict)
    coverage_revision = models.PositiveIntegerField(default=1)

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


class ProductionIssueCoverage(LedgerRecord):
    """Immutable evidence; active workshop feeding lines own the quantity budget."""
    feeding_line = ref('ProductionFeedingTaskLine', related_name='issue_coverages')
    source_kind = models.CharField(max_length=16)
    allocation = ref('PurchaseAllocation', null=True, related_name='production_coverages')
    contract = ref('PurchaseContractVersion', null=True, related_name='production_coverages')
    reservation_owner = ref('WarehouseReservationOwner', null=True, related_name='production_coverages')
    quantity = stock_quantity()
    snapshot = models.JSONField(default=dict)
    revision = models.PositiveIntegerField(default=1)
    source_key = models.CharField(max_length=100)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_issue_coverages'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['feeding_line', 'revision', 'source_key'], name='production_coverage_revision_source'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='production_coverage_positive'),
            models.CheckConstraint(condition=(Q(source_kind='contract', allocation__isnull=False, contract__isnull=False)
                | Q(source_kind='reservation', reservation_owner__isnull=False)), name='production_coverage_source_valid'),
        ]
