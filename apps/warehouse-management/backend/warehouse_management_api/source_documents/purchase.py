from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from .field_snapshots import BusinessHeaderSnapshot, SourceAuditSnapshot, BusinessLineSnapshot


class PurchaseOrder(BusinessHeaderSnapshot, SourceAuditSnapshot, CompanyOwned):
    closed_by_name = models.CharField(max_length=128, blank=True, default='')
    closed_date = models.DateField(null=True, blank=True)
    id = models.BigAutoField(primary_key=True)
    document_no = models.CharField(max_length=100, blank=True)
    task_no = models.CharField(max_length=64, blank=True, default='')
    supplier_external_id = models.CharField(max_length=64, null=True, blank=True)
    supplier_name = models.CharField(max_length=255, blank=True)
    order_date = models.DateField()
    due_date = models.DateField()
    buyer_user_id = models.CharField(max_length=64, blank=True, default='')
    buyer_name = models.CharField(max_length=128, blank=True)
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_closed_flag = models.BooleanField(null=True, blank=True)
    note = models.TextField(blank=True, default='')
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=True)
    revision = models.PositiveIntegerField(default=1)
    business_domain = models.CharField(max_length=32, blank=True, default='purchase')
    department_id = models.CharField(max_length=64, blank=True, default='')
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'purchase_orders'
        indexes = [
            models.Index(fields=['order_date'], name='idx_purchase_orders_date'),
            models.Index(fields=['supplier_name'], name='idx_purchase_orders_supplier'),
            models.Index(fields=['source_approval_flag', 'source_closed_flag'], name='idx_purchase_orders_s_cae3487f'),
            models.Index(fields=['task_no'], name='idx_purchase_orders_task_no'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_purchase_orders_no'),
        ]


class PurchaseOrderLine(BusinessLineSnapshot, CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    purchase_order = models.ForeignKey('warehouse_source_documents.PurchaseOrder', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    source_line_id = models.CharField(max_length=64, blank=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='purchase_order_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    ordered_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    historical_received_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    source_unreceived_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True, default=None)
    tax_inclusive_unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True)
    price_tax_total = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    project_external_id = models.CharField(max_length=64, null=True, blank=True)
    project_name = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'purchase_order_lines'
        indexes = [
            models.Index(fields=['material'], name='idx_purchase_order_li_fb1dc837'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['purchase_order', 'line_no'], name='uq_purchase_order_line_no'),
            models.UniqueConstraint(fields=['purchase_order', 'source_line_id'], name='uq_purchase_order_source_line'),
            models.CheckConstraint(condition=Q(line_no__gt=0), name='ck_purchase_line_no'),
            models.CheckConstraint(condition=Q(ordered_quantity__gt=0), name='ck_purchase_line_quantity'),
            models.CheckConstraint(condition=(Q(historical_received_quantity__gte=0) & Q(historical_received_quantity__lte=F('ordered_quantity'))), name='ck_purchase_line_received'),
            models.CheckConstraint(condition=Q(source_unreceived_quantity__gte=0), name='ck_purchase_line_unreceived'),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name='ck_purchase_line_price'),
            models.CheckConstraint(condition=(Q(tax_inclusive_unit_price__gte=0) & Q(price_tax_total__gte=0)), name='ck_purchase_line_tax_values'),
        ]


class PurchaseOrderWarehouseScope(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    purchase_order = models.ForeignKey('warehouse_source_documents.PurchaseOrder', on_delete=models.CASCADE, related_name='warehouse_scopes')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='purchase_order_warehouse_scopes_warehouse_id')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'purchase_order_warehouse_scopes'
        indexes = [
            models.Index(fields=['warehouse'], name='idx_purchase_scope_warehouse'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['purchase_order', 'warehouse'], name='uq_purchase_order_warehouse'),
        ]
