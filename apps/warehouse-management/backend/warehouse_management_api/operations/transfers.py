from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from ..source_documents.field_snapshots import BusinessHeaderSnapshot, BusinessLineSnapshot


class TransferOrder(BusinessHeaderSnapshot, CompanyOwned):
    source_display = models.CharField(max_length=255, blank=True, default='')
    department_name = models.CharField(max_length=255, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    document_no = models.CharField(max_length=64, blank=True)
    transfer_type = models.CharField(max_length=32, blank=True)
    from_warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='transfer_orders_from_warehouse_id')
    to_warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='transfer_orders_to_warehouse_id')
    total_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    item_count = models.IntegerField(default=0)
    status = models.CharField(max_length=16, blank=True, default='待审核')
    workflow_version=models.PositiveSmallIntegerField(default=2)
    approval_token=models.UUIDField(null=True,blank=True,unique=True)
    preparation_token=models.UUIDField(null=True,blank=True,unique=True)
    dispatch_token=models.UUIDField(null=True,blank=True,unique=True)
    arrival_token=models.UUIDField(null=True,blank=True,unique=True)
    receive_token=models.UUIDField(null=True,blank=True,unique=True)
    planned_date = models.DateField()
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    note = models.TextField(blank=True, default='')
    is_batch_transfer = models.BooleanField(default=True)
    dispatched = models.BooleanField(default=False)
    received = models.BooleanField(default=False)
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_approved_by_id = models.CharField(max_length=64, blank=True, default='')
    source_approved_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_at = models.DateTimeField(null=True, blank=True)
    source_print_count = models.IntegerField(null=True, blank=True)
    custodian_user_id = models.CharField(max_length=64, blank=True, default='')
    custodian_name = models.CharField(max_length=128, blank=True, default='')
    business_domain = models.CharField(max_length=32, blank=True, default='warehouse')
    department_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'transfer_orders'
        indexes = [
            models.Index(fields=['planned_date', 'status'], name='idx_transfer_orders_d_6eb7b651'),
            models.Index(fields=['source_approval_flag', 'planned_date'], name='idx_transfer_orders_s_cc5a36f4'),
            models.Index(fields=['from_warehouse', 'to_warehouse'], name='idx_transfer_orders_route'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'document_no'], name='uq_transfer_orders_no'),
            models.CheckConstraint(condition=~Q(from_warehouse_id=F('to_warehouse_id')), name='ck_transfer_different_e35ced60'),
            models.CheckConstraint(condition=(Q(total_quantity__gte=0) & Q(item_count__gte=0)), name='ck_transfer_order_totals'),
            models.CheckConstraint(condition=Q(source_print_count__gte=0), name='ck_transfer_order_print_count'),
        ]


class TransferOrderLine(BusinessLineSnapshot, CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    transfer_order = models.ForeignKey('warehouse_operations.TransferOrder', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    source_balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='transfer_order_lines_source_balance_id')
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='transfer_order_lines_material_id')
    to_material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='incoming_transfer_lines')
    to_material_code = models.CharField(max_length=128, blank=True)
    to_material_name = models.CharField(max_length=255, blank=True)
    to_specification = models.CharField(max_length=500, blank=True, default='')
    to_unit = models.CharField(max_length=32, blank=True)
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    category = models.CharField(max_length=64, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='transfer_order_lines_lot_id')
    to_lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='incoming_transfer_lines', null=True, blank=True)
    batch_no = models.CharField(max_length=128, blank=True)
    from_location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='transfer_order_lines_from_location_id')
    to_location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='transfer_order_lines_to_location_id')
    quantity = models.DecimalField(max_digits=20, decimal_places=6)
    source_line_id = models.CharField(max_length=64, null=True, blank=True)
    source_unit_cost = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True)
    source_cost_amount = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    source_auxiliary_outbound_linked_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    source_base_outbound_linked_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'transfer_order_lines'
        indexes = [
            models.Index(fields=['material'], name='idx_transfer_line_material'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['transfer_order', 'line_no'], name='uq_transfer_order_line_no'),
            models.UniqueConstraint(fields=['transfer_order', 'source_line_id'], name='uq_transfer_order_source_line'),
            models.UniqueConstraint(fields=['transfer_order', 'source_balance'], name='uq_transfer_order_balance'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(quantity__gt=0)), name='ck_transfer_line_values'),
            models.CheckConstraint(condition=(Q(source_unit_cost__gte=0) & Q(source_cost_amount__gte=0)), name='ck_transfer_line_source_cost'),
            models.CheckConstraint(condition=(Q(source_auxiliary_outbound_linked_quantity__gte=0) & Q(source_base_outbound_linked_quantity__gte=0)), name='ck_transfer_line_sour_123c731e'),
        ]


class TransferOrderEvent(CompanyRelated):
    command_token = models.UUIDField(null=True, blank=True, unique=True)
    command_signature = models.CharField(max_length=64, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    transfer_order = models.ForeignKey('warehouse_operations.TransferOrder', on_delete=models.CASCADE, related_name='events')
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
        db_table = 'transfer_order_events'
        indexes = [
            models.Index(fields=['transfer_order', 'occurred_at'], name='idx_transfer_events_time'),
        ]
