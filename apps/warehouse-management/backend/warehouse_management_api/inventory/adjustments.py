from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class InventoryAdjustment(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    document_no = models.CharField(max_length=64, blank=True)
    source_type = models.CharField(max_length=32, blank=True, default='manual')
    source_count = models.ForeignKey('warehouse_operations.InventoryCount', on_delete=models.PROTECT, related_name='inventory_adjustments_source_count_id', null=True, blank=True)
    adjustment_date = models.DateField()
    status = models.CharField(max_length=16, blank=True, default='已记账')
    reason = models.TextField(blank=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_adjustments'
        indexes = [
            models.Index(fields=['adjustment_date', 'status'], name='idx_inventory_adjustments_date'),
            models.Index(fields=['source_count'], name='idx_inventory_adjustm_7f999ce8'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_inventory_adjustments_no'),
        ]


class InventoryAdjustmentLine(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    adjustment = models.ForeignKey('warehouse_inventory.InventoryAdjustment', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='inventory_adjustment_lines_balance_id')
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inventory_adjustment_lines_material_id')
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='inventory_adjustment_lines_lot_id')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='inventory_adjustment_lines_warehouse_id')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inventory_adjustment_lines_location_id')
    quantity_delta = models.DecimalField(max_digits=20, decimal_places=6)
    quantity_before = models.DecimalField(max_digits=20, decimal_places=6)
    quantity_after = models.DecimalField(max_digits=20, decimal_places=6)
    locked_before = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    locked_after = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    unit_cost = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'inventory_adjustment_lines'
        indexes = [
            models.Index(fields=['balance'], name='idx_inventory_adjustm_c59503de'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['adjustment', 'line_no'], name='uq_inventory_adjustment_line'),
            models.CheckConstraint(condition=~Q(quantity_delta=0), name='ck_inventory_adjustment_delta'),
            models.CheckConstraint(condition=Q(quantity_after__gte=0), name='ck_inventory_adjustment_after'),
            models.CheckConstraint(condition=(Q(locked_after__gte=0) & Q(locked_after__lte=F('quantity_after'))), name='ck_inventory_adjustme_e9ee3855'),
        ]
