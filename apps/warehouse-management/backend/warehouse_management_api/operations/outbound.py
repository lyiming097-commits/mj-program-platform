from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from ..source_documents.field_snapshots import BusinessHeaderSnapshot, BusinessLineSnapshot, ActualSourceContext, FeedingSnapshot


class OutboundOrder(BusinessHeaderSnapshot, ActualSourceContext, CompanyOwned):
    custodian_name = models.CharField(max_length=128, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    outsourced_receipt = models.ForeignKey('warehouse_operations.InboundOrder', on_delete=models.PROTECT, null=True, blank=True, related_name='consumption_orders')
    registration_signature = models.CharField(max_length=64, blank=True, default='')
    document_no = models.CharField(max_length=64, blank=True)
    outbound_type = models.CharField(max_length=32, blank=True)
    source_display = models.CharField(max_length=255, blank=True, default='')
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=False)
    production_requisition = models.ForeignKey('warehouse_operations.ProductionRequisition', on_delete=models.PROTECT, related_name='outbound_orders_production_requisition_id', null=True, blank=True)
    production_task = models.ForeignKey('warehouse_source_documents.ProductionTask', on_delete=models.PROTECT, related_name='outbound_orders_production_task_id', null=True, blank=True)
    sales_request = models.ForeignKey('warehouse_source_documents.SalesRequest', on_delete=models.PROTECT, related_name='outbound_orders_sales_request_id', null=True, blank=True)
    sales_delivery_push = models.OneToOneField('warehouse_source_documents.SalesDeliveryPush',on_delete=models.PROTECT,null=True,blank=True,related_name='outbound_order')
    workflow_version = models.PositiveSmallIntegerField(default=2)
    prepared = models.BooleanField(default=False)
    prepared_by = models.CharField(max_length=128,blank=True,default='')
    prepared_at = models.DateTimeField(null=True,blank=True)
    sales_approval = models.ForeignKey('warehouse_source_documents.SalesRequestApproval', on_delete=models.PROTECT, related_name='outbound_orders_sales_approval_id', null=True, blank=True)
    transfer_order = models.ForeignKey('warehouse_operations.TransferOrder', on_delete=models.PROTECT, related_name='outbound_orders_transfer_order_id', null=True, blank=True)
    task_no = models.CharField(max_length=64, blank=True, default='')
    sales_order_no = models.CharField(max_length=64, blank=True, default='')
    target_external_id = models.CharField(max_length=64, null=True, blank=True)
    target_name = models.CharField(max_length=255, blank=True, default='')
    receiver_user_id = models.CharField(max_length=64, blank=True, default='')
    receiver_name = models.CharField(max_length=128, blank=True, default='')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='outbound_orders_warehouse_id',null=True,blank=True)
    location_summary = models.CharField(max_length=500, blank=True, default='')
    total_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    item_count = models.IntegerField(default=0)
    status = models.CharField(max_length=16, blank=True, default='待审核')
    document_date = models.DateField()
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    priority = models.CharField(max_length=16, blank=True, default='normal')
    note = models.TextField(blank=True, default='')
    stock_posted = models.BooleanField(default=False)
    receipt_token = models.UUIDField(null=True, blank=True, unique=True)
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_approved_by_id = models.CharField(max_length=64, blank=True, default='')
    source_approved_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_at = models.DateTimeField(null=True, blank=True)
    source_print_count = models.IntegerField(null=True, blank=True)
    sales_method = models.CharField(max_length=64, blank=True, default='')
    department_name = models.CharField(max_length=255, blank=True, default='')
    business_domain = models.CharField(max_length=32, blank=True, default='warehouse')
    department_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outbound_orders'
        indexes = [
            models.Index(fields=['document_date', 'status'], name='idx_outbound_orders_d_9d60f721'),
            models.Index(fields=['production_requisition'], name='idx_outbound_orders_r_56731fef'),
            models.Index(fields=['production_task'], name='idx_outbound_orders_production'),
            models.Index(fields=['sales_request'], name='idx_outbound_orders_sales'),
            models.Index(fields=['transfer_order'], name='idx_outbound_orders_transfer'),
            models.Index(fields=['source_approval_flag', 'document_date'], name='idx_outbound_orders_s_a07e55e9'),
            models.Index(fields=['source_document_id'], name='idx_outbound_orders_source'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_outbound_orders_no'),
            models.CheckConstraint(condition=(Q(total_quantity__gte=0) & Q(item_count__gte=0)), name='ck_outbound_order_totals'),
            models.CheckConstraint(condition=Q(source_print_count__gte=0), name='ck_outbound_order_print_count'),
        ]


class OutboundOrderLine(BusinessLineSnapshot, FeedingSnapshot, CompanyRelated):
    outsourced_feeding_line = models.ForeignKey('warehouse_source_documents.OutsourcedFeedingLine', on_delete=models.PROTECT, null=True, blank=True)
    id = models.BigAutoField(primary_key=True)
    outbound_order = models.ForeignKey('warehouse_operations.OutboundOrder', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='outbound_order_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='outbound_order_lines_balance_id',null=True,blank=True)
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='outbound_order_lines_lot_id',null=True,blank=True)
    batch_no = models.CharField(max_length=128, blank=True)
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='outbound_order_lines_location_id',null=True,blank=True)
    barcode = models.CharField(max_length=512, blank=True, default='')
    quantity = models.DecimalField(max_digits=20, decimal_places=6)
    source_line_id = models.CharField(max_length=64, null=True, blank=True)
    source_unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True)
    source_amount = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    project_external_id = models.CharField(max_length=64, null=True, blank=True)
    project_name = models.CharField(max_length=255, blank=True, default='')
    production_feeding_line = models.ForeignKey('warehouse_source_documents.ProductionFeedingLine', on_delete=models.PROTECT, related_name='outbound_order_lines_production_feeding_line_id', null=True, blank=True)
    production_requisition_line = models.ForeignKey('warehouse_operations.ProductionRequisitionLine', on_delete=models.PROTECT, related_name='outbound_order_lines_production_requisition_line_id', null=True, blank=True)
    sales_request_line = models.ForeignKey('warehouse_source_documents.SalesRequestLine', on_delete=models.PROTECT, related_name='outbound_order_lines_sales_request_line_id', null=True, blank=True)
    sales_delivery_push_line = models.ForeignKey('warehouse_source_documents.SalesDeliveryPushLine',on_delete=models.PROTECT,null=True,blank=True,related_name='outbound_lines')
    transfer_order_line = models.ForeignKey('warehouse_operations.TransferOrderLine', on_delete=models.PROTECT, related_name='outbound_order_lines_transfer_order_line_id', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outbound_order_lines'
        indexes = [
            models.Index(fields=['balance'], name='idx_outbound_line_balance'),
            models.Index(fields=['production_feeding_line'], name='idx_outbound_line_feeding'),
            models.Index(fields=['production_requisition_line'], name='idx_outbound_line_requisition'),
            models.Index(fields=['sales_request_line'], name='idx_outbound_line_sales'),
            models.Index(fields=['transfer_order_line'], name='idx_outbound_line_transfer'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['outbound_order', 'line_no'], name='uq_outbound_order_line_no'),
            models.UniqueConstraint(fields=['outbound_order', 'source_line_id'], name='uq_outbound_order_source_line'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(quantity__gt=0)), name='ck_outbound_line_values'),
            models.CheckConstraint(condition=(Q(source_unit_price__gte=0) & Q(source_amount__gte=0)), name='ck_outbound_line_source_values'),
        ]


class OutboundOrderEvent(CompanyRelated):
    command_token = models.UUIDField(null=True, blank=True, unique=True)
    command_signature = models.CharField(max_length=64, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    outbound_order = models.ForeignKey('warehouse_operations.OutboundOrder', on_delete=models.CASCADE, related_name='events')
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
        db_table = 'outbound_order_events'
        indexes = [
            models.Index(fields=['outbound_order', 'occurred_at'], name='idx_outbound_events_time'),
        ]
