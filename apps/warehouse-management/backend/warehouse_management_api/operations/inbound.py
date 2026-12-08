from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from ..source_documents.field_snapshots import BusinessHeaderSnapshot, BusinessLineSnapshot, ActualSourceContext


class InboundOrder(BusinessHeaderSnapshot, ActualSourceContext, CompanyOwned):
    source_print_count = models.PositiveIntegerField(null=True, blank=True)
    department_name = models.CharField(max_length=255, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    document_no = models.CharField(max_length=64, blank=True)
    inbound_type = models.CharField(max_length=32, blank=True)
    source_display = models.CharField(max_length=255, blank=True, default='')
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=False)
    purchase_order = models.ForeignKey('warehouse_source_documents.PurchaseOrder', on_delete=models.PROTECT, related_name='inbound_orders_purchase_order_id', null=True, blank=True)
    outsourced_order = models.ForeignKey('warehouse_source_documents.OutsourcedOrder', on_delete=models.PROTECT, related_name='inbound_orders', null=True, blank=True)
    production_task = models.ForeignKey('warehouse_source_documents.ProductionTask', on_delete=models.PROTECT, related_name='inbound_orders_production_task_id', null=True, blank=True)
    task_no = models.CharField(max_length=64, blank=True, default='')
    party_external_id = models.CharField(max_length=64, null=True, blank=True)
    party_name = models.CharField(max_length=255, blank=True, default='')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='inbound_orders_warehouse_id')
    default_location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inbound_orders_default_location_id', null=True, blank=True)
    total_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    item_count = models.IntegerField(default=0)
    status = models.CharField(max_length=16, blank=True, default='草稿')
    document_date = models.DateField()
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    priority = models.CharField(max_length=16, blank=True, default='normal')
    note = models.TextField(blank=True, default='')
    arrival_verified = models.BooleanField(default=False)
    arrival_note = models.TextField(blank=True, default='')
    stock_posted = models.BooleanField(default=False)
    workflow_version = models.PositiveSmallIntegerField(default=2)
    source_revision = models.PositiveIntegerField(null=True, blank=True)
    registration_token = models.UUIDField(null=True, blank=True, db_index=True)
    registration_signature = models.CharField(max_length=64, blank=True, default='')
    quality_checked = models.BooleanField(default=False)
    quality_checked_by = models.CharField(max_length=128, blank=True, default='')
    quality_checked_at = models.DateTimeField(null=True, blank=True)
    quality_note = models.TextField(blank=True, default='')
    purchase_posted = models.BooleanField(default=False)
    manual_receipt = models.BooleanField(default=False)
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_approved_by_id = models.CharField(max_length=64, blank=True, default='')
    source_approved_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_at = models.DateTimeField(null=True, blank=True)
    custodian_user_id = models.CharField(max_length=64, blank=True, default='')
    custodian_name = models.CharField(max_length=128, blank=True, default='')
    receipt_token = models.UUIDField(null=True, blank=True)
    business_domain = models.CharField(max_length=32, blank=True, default='warehouse')
    department_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inbound_orders'
        indexes = [
            models.Index(fields=['document_date', 'status'], name='idx_inbound_orders_date_status'),
            models.Index(fields=['purchase_order'], name='idx_inbound_orders_purchase'),
            models.Index(fields=['production_task'], name='idx_inbound_orders_production'),
            models.Index(fields=['source_approval_flag', 'document_date'], name='idx_inbound_orders_so_a72d0ac9'),
            models.Index(fields=['receipt_token'], name='idx_inbound_orders_re_11c85c24'),
            models.Index(fields=['source_document_id'], name='idx_inbound_orders_source'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_inbound_orders_no'),
            models.CheckConstraint(condition=(Q(total_quantity__gte=0) & Q(item_count__gte=0)), name='ck_inbound_order_totals'),
        ]


class InboundOrderLine(BusinessLineSnapshot, CompanyRelated):
    source_tax_inclusive_unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True)
    source_price_tax_total = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    project_external_id = models.CharField(max_length=64, blank=True, default='')
    project_name = models.CharField(max_length=255, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    inbound_order = models.ForeignKey('warehouse_operations.InboundOrder', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inbound_order_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='inbound_order_lines_lot_id')
    batch_no = models.CharField(max_length=128, blank=True)
    barcode = models.CharField(max_length=512, blank=True, default='')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inbound_order_lines_location_id', null=True, blank=True)
    registered_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    actual_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    accepted_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    rejected_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    quality_note = models.TextField(blank=True, default='')
    outsourced_order_line = models.ForeignKey('warehouse_source_documents.OutsourcedOrderLine', on_delete=models.PROTECT, null=True, blank=True, related_name='inbound_lines')
    original_issue_line = models.ForeignKey('warehouse_operations.OutboundOrderLine', on_delete=models.PROTECT, null=True, blank=True, related_name='return_lines')
    source_line_id = models.CharField(max_length=64, null=True, blank=True)
    source_unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True)
    source_amount = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    purchase_order_line = models.ForeignKey('warehouse_source_documents.PurchaseOrderLine', on_delete=models.PROTECT, related_name='inbound_order_lines_purchase_order_line_id', null=True, blank=True)
    production_output_line = models.ForeignKey('warehouse_source_documents.ProductionOutputLine', on_delete=models.PROTECT, related_name='inbound_order_lines_production_output_line_id', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inbound_order_lines'
        indexes = [
            models.Index(fields=['purchase_order_line'], name='idx_inbound_line_purchase'),
            models.Index(fields=['production_output_line'], name='idx_inbound_line_production'),
            models.Index(fields=['material', 'lot', 'location'], name='idx_inbound_line_inventory_dim'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['inbound_order', 'line_no'], name='uq_inbound_order_line_no'),
            models.UniqueConstraint(fields=['inbound_order', 'source_line_id'], name='uq_inbound_order_source_line'),
            models.CheckConstraint(condition=Q(line_no__gt=0), name='ck_inbound_line_no'),
            models.CheckConstraint(condition=(Q(registered_quantity__gte=0) & Q(actual_quantity__gte=0)), name='ck_inbound_line_quantities'),
            models.CheckConstraint(condition=(Q(accepted_quantity__isnull=True, rejected_quantity__isnull=True) | Q(accepted_quantity__isnull=False, rejected_quantity__isnull=False, accepted_quantity__gte=0, rejected_quantity__gte=0, actual_quantity=F('accepted_quantity')+F('rejected_quantity'))), name='ck_inbound_quality_quantities'),
            models.CheckConstraint(condition=(Q(source_unit_price__gte=0) & Q(source_amount__gte=0)), name='ck_inbound_line_source_values'),
        ]


class InboundPutawayAssignment(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    inbound_order = models.OneToOneField('warehouse_operations.InboundOrder', on_delete=models.CASCADE, related_name='putaway_assignments', unique=True)
    assignee_user_id = models.CharField(max_length=64, blank=True, default='')
    assignee_name = models.CharField(max_length=128, blank=True)
    source_signature = models.CharField(max_length=255, blank=True)
    assigned_by_id = models.CharField(max_length=64, blank=True, default='')
    assigned_by_name = models.CharField(max_length=128, blank=True)
    assigned_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inbound_putaway_assignments'
        indexes = [
            models.Index(fields=['assignee_user_id', 'completed_at'], name='idx_putaway_assignee_complete'),
        ]


class InboundOrderEvent(CompanyRelated):
    command_token = models.UUIDField(null=True, blank=True, unique=True)
    command_signature = models.CharField(max_length=64, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    inbound_order = models.ForeignKey('warehouse_operations.InboundOrder', on_delete=models.CASCADE, related_name='events')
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
        db_table = 'inbound_order_events'
        indexes = [
            models.Index(fields=['inbound_order', 'occurred_at'], name='idx_inbound_events_time'),
        ]
