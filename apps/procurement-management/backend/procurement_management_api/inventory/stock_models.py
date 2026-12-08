"""Immutable display snapshots. Business reservations still reference live facts."""
from django.db import models
from ..shared.models import Record, ref, stock_quantity as qty


class WarehouseStockSnapshot(Record):
    content_owner = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT, related_name='content_references')
    display_digest = models.CharField(max_length=64, blank=True, null=True)
    as_of = models.DateTimeField(db_index=True)
    scope_signature = models.CharField(max_length=128)
    content_signature = models.CharField(max_length=128)
    source_snapshot_id = models.CharField(max_length=128, blank=True)
    companies = models.JSONField(default=list)
    material_count = models.PositiveIntegerField(default=0)

    class Meta(Record.Meta):
        db_table = 'warehouse_stock_snapshots'


class WarehouseStockRow(Record):
    snapshot = models.ForeignKey(WarehouseStockSnapshot, on_delete=models.CASCADE)
    material_id = models.CharField(max_length=128)
    code = models.CharField(max_length=128, db_index=True)
    name = models.CharField(max_length=255, db_index=True)
    model = models.TextField(blank=True, db_index=True)
    unit = models.CharField(max_length=32)
    status = models.CharField(max_length=32, db_index=True)
    safety = qty(0)
    qualified = qty(0)
    occupied = qty(0)
    pending = qty(0)
    allocatable = qty(0)
    payload = models.JSONField()

    class Meta(Record.Meta):
        db_table = 'warehouse_stock_rows'
        constraints = [models.UniqueConstraint(fields=['snapshot', 'material_id'], name='stock_snapshot_material')]
        indexes = [models.Index(fields=['snapshot', 'code', 'material_id'], name='stock_page_order'),
                   models.Index(fields=['snapshot', 'qualified', 'allocatable'], name='stock_quantities'),
                   models.Index(fields=['snapshot', 'id'], name='stock_cleanup_order')]


class WarehouseStockPosition(Record):
    row = models.ForeignKey(WarehouseStockRow, on_delete=models.CASCADE, related_name='positions')
    fact = ref('WarehouseInventoryFact')
    company_id = models.CharField(max_length=128, db_index=True)
    qualified = qty(0)
    occupied = qty(0)
    pending = qty(0)
    allocatable = qty(0)
    payload = models.JSONField()

    class Meta(Record.Meta):
        db_table = 'warehouse_stock_positions'
        constraints = [models.UniqueConstraint(fields=['row', 'fact'], name='stock_row_position')]


class WarehouseStockRefresh(Record):
    status = models.CharField(max_length=16, default='queued', db_index=True)
    scope = models.CharField(max_length=16, default='all')
    trigger = models.CharField(max_length=16, default='scheduled')
    actor_user_id = models.CharField(max_length=64, blank=True)
    is_proxy = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    lease_token = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    snapshot = ref('WarehouseStockSnapshot', null=True)

    class Meta(Record.Meta):
        db_table = 'warehouse_stock_refreshes'
        constraints = [models.UniqueConstraint(fields=['scope'], condition=models.Q(status__in=['queued', 'running']), name='stock_one_active_refresh')]


class WarehouseStockState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    snapshot = ref('WarehouseStockSnapshot', null=True)
    next_refresh_at = models.DateTimeField(null=True)

    class Meta:
        app_label = 'procurement_management_api'
        db_table = 'warehouse_stock_state'
