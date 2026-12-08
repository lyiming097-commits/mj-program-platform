"""One current fact per physical warehouse position, shared by all ledgers."""
from django.db import models
from ..shared.models import Record, ref


class WarehouseInventoryFact(Record):
    company_external_id = models.CharField(max_length=128)
    company_name = models.CharField(max_length=255)
    warehouse_external_id = models.CharField(max_length=128)
    warehouse_name = models.CharField(max_length=255)
    material_external_id = models.CharField(max_length=128)
    item = ref('Item', null=True)
    item_code = models.CharField(max_length=128)
    item_name = models.CharField(max_length=255)
    unit = models.CharField(max_length=32)
    qualified_on_hand = models.DecimalField(max_digits=22, decimal_places=6)
    reserved_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    business_reserved_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    available_quantity = models.DecimalField(max_digits=22, decimal_places=6, null=True)
    pending_inspection_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    allocatable = models.BooleanField(default=False)
    is_current = models.BooleanField(default=True)
    content_signature = models.CharField(max_length=64)
    as_of = models.DateTimeField()

    source_app = 'warehouse-management'
    ledger_id = None

    @property
    def source_revision(self):
        return self.row_version

    class Meta(Record.Meta):
        db_table = 'warehouse_inventory_facts'
        constraints = [
            models.UniqueConstraint(fields=['company_external_id', 'warehouse_external_id', 'material_external_id'], name='warehouse_physical_position'),
            models.CheckConstraint(condition=models.Q(qualified_on_hand__gte=0, reserved_quantity__gte=0, pending_inspection_quantity__gte=0), name='warehouse_fact_nonnegative'),
        ]


class WarehouseMaterialThreshold(Record):
    """Warehouse-owned material threshold, including materials with no stock."""
    material_external_id = models.CharField(max_length=128, unique=True)
    item = ref('Item', null=True)
    item_code = models.CharField(max_length=128)
    unit = models.CharField(max_length=32)
    safety_quantity = models.DecimalField(max_digits=22, decimal_places=6)
    is_current = models.BooleanField(default=True)
    as_of = models.DateTimeField()

    class Meta(Record.Meta):
        db_table = 'warehouse_material_thresholds'
        constraints = [models.CheckConstraint(condition=models.Q(safety_quantity__gte=0), name='warehouse_safety_nonnegative')]

