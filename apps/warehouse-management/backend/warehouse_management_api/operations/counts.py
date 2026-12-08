from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class InventoryCount(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    document_no = models.CharField(max_length=64, blank=True)
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='inventory_counts_warehouse_id')
    scope_description = models.CharField(max_length=255, blank=True)
    planned_date = models.DateField()
    status = models.CharField(max_length=16, blank=True, default='待开始')
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    difference_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    note = models.TextField(blank=True, default='')
    business_domain = models.CharField(max_length=32, blank=True, default='warehouse')
    department_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_counts'
        indexes = [
            models.Index(fields=['planned_date', 'status'], name='idx_inventory_counts__bf1b4286'),
            models.Index(fields=['warehouse', 'status'], name='idx_inventory_counts_warehouse'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_inventory_counts_no'),
        ]


class InventoryCountLine(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    inventory_count = models.ForeignKey('warehouse_operations.InventoryCount', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='inventory_count_lines_balance_id')
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inventory_count_lines_material_id')
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='inventory_count_lines_lot_id')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inventory_count_lines_location_id')
    book_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    counted_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    difference_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    line_status = models.CharField(max_length=16, blank=True, default='待盘点')
    counted_by_id = models.CharField(max_length=64, blank=True, default='')
    counted_by_name = models.CharField(max_length=128, blank=True, default='')
    counted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_count_lines'
        indexes = [
            models.Index(fields=['inventory_count', 'line_status'], name='idx_inventory_count_l_b3802349'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['inventory_count', 'line_no'], name='uq_inventory_count_line_no'),
            models.UniqueConstraint(fields=['inventory_count', 'balance'], name='uq_inventory_count_balance'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(book_quantity__gte=0)), name='ck_inventory_count_line_values'),
            models.CheckConstraint(condition=(Q(counted_quantity__isnull=True) | Q(counted_quantity__gte=0)), name='ck_inventory_count_counted'),
        ]


class InventoryCountEvent(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    inventory_count = models.ForeignKey('warehouse_operations.InventoryCount', on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=32, blank=True, default='note')
    from_status = models.CharField(max_length=16, blank=True, default='')
    to_status = models.CharField(max_length=16, blank=True, default='')
    occurred_at = models.DateTimeField()
    actor_user_id = models.CharField(max_length=64, blank=True, default='')
    actor_name = models.CharField(max_length=128, blank=True)
    text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    effective_user_id = models.CharField(max_length=64, blank=True, default="")
    effective_user_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = 'inventory_count_events'
        indexes = [
            models.Index(fields=['inventory_count', 'occurred_at'], name='idx_inventory_count_e_79153065'),
        ]
