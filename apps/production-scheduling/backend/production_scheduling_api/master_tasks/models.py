"""Product demand coordination; execution remains in the existing workshop tables."""
from django.db import models
from django.db.models import Q
from ..shared.models import Record, ref, stock_quantity


class ProductionMasterTask(Record):
    source_app = models.CharField(max_length=64)
    source_ledger_id = models.UUIDField()
    source_order_id = models.UUIDField()
    source_product_id = models.UUIDField()
    order_number = models.CharField(max_length=128)
    contract_name = models.CharField(max_length=255, blank=True)
    product_code = models.CharField(max_length=128)
    product_name = models.CharField(max_length=255)
    product_model = models.CharField(max_length=500, blank=True)
    unit = models.CharField(max_length=32)
    required_quantity = stock_quantity(null=True)
    due_date = models.DateField(null=True)
    confirmed_at = models.DateTimeField(null=True)
    source_version = models.PositiveBigIntegerField(default=0)
    source_signature = models.CharField(max_length=64, blank=True)
    snapshot = models.JSONField(default=dict)
    active = models.BooleanField(default=True)
    withdrawn = models.BooleanField(default=False)
    progress_revision = models.PositiveBigIntegerField(default=0)
    progress_digest = models.CharField(max_length=64, blank=True)
    progress_checked_at = models.DateTimeField(null=True, db_index=True)

    class Meta(Record.Meta):
        db_table = 'production_master_tasks'
        constraints = [models.UniqueConstraint(fields=['source_app', 'source_ledger_id', 'source_order_id', 'source_product_id'], name='production_master_source_unique'),
                       models.CheckConstraint(condition=Q(required_quantity__isnull=True) | Q(required_quantity__gte=0), name='production_master_quantity_valid')]
        indexes = [models.Index(fields=['active', '-confirmed_at', 'id'], name='production_master_page')]


class ProductionMasterDemand(Record):
    master = ref('ProductionMasterTask', related_name='demands')
    source_key = models.CharField(max_length=200)
    kind = models.CharField(max_length=16)
    split_key = models.CharField(max_length=128, blank=True)
    quantity = stock_quantity()
    item = models.JSONField()
    final_output = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = 'production_master_demands'
        constraints = [models.UniqueConstraint(fields=['master', 'source_key'], name='production_master_demand_unique'),
                       models.CheckConstraint(condition=Q(quantity__gte=0), name='production_master_demand_positive')]


class ProductionMasterRevision(Record):
    master = ref('ProductionMasterTask', related_name='revisions')
    source_version = models.PositiveBigIntegerField()
    signature = models.CharField(max_length=64)
    snapshot = models.JSONField()

    class Meta(Record.Meta):
        db_table = 'production_master_revisions'
        constraints = [models.UniqueConstraint(fields=['master', 'source_version'], name='production_master_revision_unique')]


class ProductionMasterSheetLine(Record):
    master = ref('ProductionMasterTask', related_name='sheet_lines')
    line = models.OneToOneField('production_scheduling_api.ReceivedProductionLine', on_delete=models.PROTECT, related_name='master_link')
    demand_key = models.CharField(max_length=200)

    class Meta(Record.Meta):
        db_table = 'production_master_sheet_lines'


class ProductionMasterExecution(Record):
    master = ref('ProductionMasterTask', related_name='executions')
    task = models.OneToOneField('production_scheduling_api.WorkshopTask', on_delete=models.PROTECT, related_name='master_link')
    batch = ref('ProductionIncomingBatch', related_name='master_executions')
    demand_key = models.CharField(max_length=200)
    output_key = models.CharField(max_length=200)

    class Meta(Record.Meta):
        db_table = 'production_master_executions'
