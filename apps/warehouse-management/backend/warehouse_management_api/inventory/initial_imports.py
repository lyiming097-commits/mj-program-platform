from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class InitialStockImport(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='initial_stock_imports_warehouse_id')
    balance_as_of_date = models.DateField()
    fiscal_year = models.IntegerField()
    fiscal_period = models.IntegerField()
    file_name = models.CharField(max_length=255, blank=True, default='')
    status = models.CharField(max_length=16, blank=True, default='预览')
    total_rows = models.IntegerField(default=0)
    valid_rows = models.IntegerField(default=0)
    imported_rows = models.IntegerField(default=0)
    error_rows = models.IntegerField(default=0)
    imported_by_id = models.CharField(max_length=64, blank=True, default='')
    imported_by_name = models.CharField(max_length=128, blank=True, default='')
    imported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'initial_stock_imports'
        indexes = [
            models.Index(fields=['warehouse', 'created_at'], name='idx_initial_import_warehouse'),
            models.Index(fields=['status'], name='idx_initial_import_status'),
        ]
        constraints = [
            models.CheckConstraint(condition=(Q(fiscal_year__gt=0) & Q(fiscal_period__gt=0)), name='ck_initial_import_fis_24ae3c10'),
            models.CheckConstraint(condition=(Q(total_rows__gte=0) & (Q(valid_rows__gte=0) & (Q(imported_rows__gte=0) & Q(error_rows__gte=0)))), name='ck_initial_import_counts'),
        ]


class InitialStockImportRow(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    import_job = models.ForeignKey('warehouse_inventory.InitialStockImport', on_delete=models.CASCADE, related_name='initial_stock_import_rows_import_id', db_column='import_id')
    row_number = models.IntegerField()
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='initial_stock_import_rows_material_id', null=True, blank=True)
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    material_category = models.CharField(max_length=64, blank=True, default='未分类')
    specification = models.CharField(max_length=500, blank=True, default='未填写')
    unit = models.CharField(max_length=32, blank=True, default='件')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='initial_stock_import_rows_location_id', null=True, blank=True)
    location_code = models.CharField(max_length=64, blank=True, default='待分配')
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='initial_stock_import_rows_lot_id', null=True, blank=True)
    batch_no = models.CharField(max_length=128, blank=True, default='期初')
    on_hand_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    locked_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    safety_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    unit_cost = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    row_status = models.CharField(max_length=16, blank=True, default='待校验')
    error_message = models.TextField(blank=True, default='')
    applied_balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='initial_stock_import_rows_applied_balance_id', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'initial_stock_import_rows'
        indexes = [
            models.Index(fields=['import_job', 'row_status'], name='idx_initial_import_row_status'),
            models.Index(fields=['material_code'], name='idx_initial_import_ma_8e250129'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['import_job', 'row_number'], name='uq_initial_import_row_number'),
            models.CheckConstraint(condition=Q(row_number__gt=0), name='ck_initial_import_row_positive'),
            models.CheckConstraint(condition=Q(on_hand_quantity__gte=0), name='ck_initial_import_on_hand'),
            models.CheckConstraint(condition=(Q(locked_quantity__gte=0) & Q(locked_quantity__lte=F('on_hand_quantity'))), name='ck_initial_import_locked'),
            models.CheckConstraint(condition=(Q(safety_quantity__gte=0) & Q(unit_cost__gte=0)), name='ck_initial_import_values'),
        ]
