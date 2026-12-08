from django.db import models
import uuid


class ProcurementConnection(models.Model):
    feeding_cursor = models.TextField(blank=True, default='')
    feeding_window_until = models.DateTimeField(null=True)
    feeding_last_success_at = models.DateTimeField(null=True)
    feeding_error = models.TextField(blank=True, default='')
    production_cursor = models.TextField(blank=True, default='')
    production_window_until = models.DateTimeField(null=True)
    production_last_success_at = models.DateTimeField(null=True)
    production_error = models.TextField(blank=True, default='')
    company = models.OneToOneField('warehouse_companies.WarehouseCompany', on_delete=models.PROTECT)
    ledger_id = models.UUIDField(unique=True)
    ledger_name = models.CharField(max_length=255)
    warehouse_ids = models.JSONField(default=list)
    enabled = models.BooleanField(default=True)
    version = models.PositiveBigIntegerField(default=1)
    checkpoint = models.DateTimeField(null=True)
    window_since = models.DateTimeField(null=True)
    window_until = models.DateTimeField(null=True)
    window_full = models.BooleanField(default=False)
    cursor = models.TextField(blank=True)
    last_full_at = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True)
    retry_requested = models.BooleanField(default=True)
    lease_owner = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'procurement_connections'


class ProcurementMaterialBinding(models.Model):
    connection = models.ForeignKey(ProcurementConnection, on_delete=models.PROTECT, related_name='material_bindings')
    item_id = models.UUIDField()
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT)
    source_code = models.CharField(max_length=128)
    source_unit = models.CharField(max_length=32)

    class Meta:
        db_table = 'procurement_material_bindings'
        constraints = [models.UniqueConstraint(fields=['connection','item_id'], name='procurement_item_binding'),
                       models.UniqueConstraint(fields=['connection','material'], name='procurement_material_binding')]


class ProcurementSourceBinding(models.Model):
    connection = models.ForeignKey(ProcurementConnection, on_delete=models.PROTECT, related_name='sources')
    order_id = models.UUIDField(unique=True)
    purchase_order = models.OneToOneField('warehouse_source_documents.PurchaseOrder', on_delete=models.PROTECT, null=True, blank=True)
    outsourced_order = models.OneToOneField('warehouse_source_documents.OutsourcedOrder', on_delete=models.PROTECT, null=True, blank=True)
    contract_id = models.UUIDField(null=True)
    status = models.CharField(max_length=16, default='pending')
    error = models.TextField(blank=True)
    source_snapshot = models.JSONField(default=dict)
    applied_signature = models.CharField(max_length=64, blank=True)
    last_success_at = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'procurement_source_bindings'
        constraints = [models.CheckConstraint(condition=~(models.Q(purchase_order__isnull=False) & models.Q(outsourced_order__isnull=False)), name='procurement_single_source')]


class ProcurementOutbox(models.Model):
    connection = models.ForeignKey(ProcurementConnection, on_delete=models.PROTECT, related_name='messages')
    kind = models.CharField(max_length=16)
    source_key = models.CharField(max_length=160)
    revision = models.PositiveBigIntegerField()
    payload = models.JSONField()
    content_signature = models.CharField(max_length=64)
    status = models.CharField(max_length=16, default='pending')
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True)
    lease_owner = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        db_table = 'procurement_outbox'
        constraints = [models.UniqueConstraint(fields=['kind','source_key','revision'], name='procurement_outbox_version')]


class ProcurementReadFact(models.Model):
    """Versioned export metadata; never changes warehouse business documents."""
    connection = models.ForeignKey(ProcurementConnection, on_delete=models.CASCADE)
    resource = models.CharField(max_length=16)
    source_key = models.CharField(max_length=160)
    revision = models.PositiveBigIntegerField(default=1)
    content_signature = models.CharField(max_length=64)
    payload = models.JSONField()

    class Meta:
        db_table = 'procurement_read_facts'
        constraints = [models.UniqueConstraint(fields=['connection', 'resource', 'source_key'], name='procurement_read_identity')]


class ProcurementReadSnapshot(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    connection = models.ForeignKey(ProcurementConnection, on_delete=models.CASCADE)
    resource = models.CharField(max_length=16)
    scope_signature = models.CharField(max_length=64)
    row_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'procurement_read_snapshots'


class ProcurementInventorySnapshot(models.Model):
    """Global, immutable inventory read; independent of document connections."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scope_signature = models.CharField(max_length=64)
    content_signature = models.CharField(max_length=64)
    filters = models.JSONField(default=list)
    companies = models.JSONField(default=list)
    row_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'procurement_inventory_snapshots'


class ProcurementReadSnapshotRow(models.Model):
    snapshot = models.ForeignKey(ProcurementReadSnapshot, on_delete=models.CASCADE, related_name='rows', db_index=False)
    position = models.PositiveIntegerField()
    source_key = models.CharField(max_length=160)
    payload = models.JSONField()

    class Meta:
        db_table = 'procurement_read_snapshot_rows'
        constraints = [
            models.UniqueConstraint(fields=['snapshot', 'position'], name='procurement_read_row_position'),
            models.UniqueConstraint(fields=['snapshot', 'source_key'], name='procurement_read_row_key'),
        ]


class ProcurementInventorySnapshotRow(models.Model):
    snapshot = models.ForeignKey(ProcurementInventorySnapshot, on_delete=models.CASCADE, related_name='rows', db_index=False)
    position = models.PositiveIntegerField()
    source_key = models.CharField(max_length=160)
    payload = models.JSONField()

    class Meta:
        db_table = 'procurement_inventory_snapshot_rows'
        constraints = [
            models.UniqueConstraint(fields=['snapshot', 'position'], name='procurement_stock_row_position'),
            models.UniqueConstraint(fields=['snapshot', 'source_key'], name='procurement_stock_row_key'),
        ]


from .finished_inbounds.models import ProcurementFinishedInbound  # noqa: E402,F401
from .production.models import ProcurementProductionBinding  # noqa: E402,F401
