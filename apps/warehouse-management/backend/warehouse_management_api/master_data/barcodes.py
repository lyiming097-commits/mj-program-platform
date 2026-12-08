from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


class BarcodeRule(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    barcode_type = models.CharField(max_length=32, blank=True)
    prefix = models.CharField(max_length=32, blank=True)
    format_pattern = models.CharField(max_length=255, blank=True)
    scene = models.CharField(max_length=255, blank=True, default='')
    template = models.CharField(max_length=128, blank=True, default='')
    binding_rule = models.CharField(max_length=128, blank=True, default='')
    status = models.CharField(max_length=16, blank=True, default='启用')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'barcode_rules'
        indexes = [
            models.Index(fields=['status'], name='idx_barcode_rules_status'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'barcode_type'], name='uq_barcode_rules_type'),
        ]


class BarcodeLabel(CompanyOwned):
    id = models.BigAutoField(primary_key=True)
    code = models.CharField(max_length=512, blank=True)
    barcode_type = models.CharField(max_length=32, blank=True)
    target_type = models.CharField(max_length=32, blank=True, default='snapshot')
    target_id = models.CharField(max_length=128, blank=True, default='')
    target_snapshot = models.CharField(max_length=500, blank=True)
    scene = models.CharField(max_length=128, blank=True, default='')
    printed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, blank=True, default='待打印')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'barcode_labels'
        indexes = [
            models.Index(fields=['barcode_type', 'status'], name='idx_barcode_labels_type_status'),
            models.Index(fields=['target_type', 'target_id'], name='idx_barcode_labels_target'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'code'], name='uq_barcode_labels_code'),
        ]


class BarcodeLabelWarehouseScope(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    barcode_label = models.ForeignKey('warehouse_master_data.BarcodeLabel', on_delete=models.CASCADE, related_name='barcode_label_warehouse_scopes_barcode_label_id')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.CASCADE, related_name='barcode_label_warehouse_scopes_warehouse_id')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'barcode_label_warehouse_scopes'
        indexes = [
            models.Index(fields=['warehouse'], name='idx_barcode_scope_warehouse'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['barcode_label', 'warehouse'], name='uq_barcode_label_warehouse'),
        ]
