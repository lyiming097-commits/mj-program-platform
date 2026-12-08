from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from ..source_documents.field_snapshots import BusinessHeaderSnapshot, BusinessLineSnapshot, ActualSourceContext, FeedingSnapshot


class ProductionRequisition(BusinessHeaderSnapshot, ActualSourceContext, CompanyOwned):
    procurement_generated = models.BooleanField(default=False)
    custodian_name = models.CharField(max_length=128, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    requisition_no = models.CharField(max_length=64, blank=True)
    production_task = models.ForeignKey('warehouse_source_documents.ProductionTask', on_delete=models.PROTECT, related_name='production_requisitions_production_task_id')
    status = models.CharField(max_length=16, blank=True, default='草稿')
    workflow_version=models.PositiveSmallIntegerField(default=2)
    source_revision=models.PositiveIntegerField(null=True,blank=True)
    prepared_at=models.DateTimeField(null=True,blank=True)
    prepared_by=models.CharField(max_length=128,blank=True,default='')
    revision = models.BigIntegerField(default=1)
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='production_requisitions_warehouse_id')
    requisition_date = models.DateField()
    department_id = models.CharField(max_length=64, blank=True, default='')
    department_name = models.CharField(max_length=255, blank=True, default='')
    receiver_user_id = models.CharField(max_length=64, blank=True, default='')
    receiver_name = models.CharField(max_length=128, blank=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    note = models.TextField(blank=True, default='')
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_approved_by_id = models.CharField(max_length=64, blank=True, default='')
    source_approved_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_at = models.DateTimeField(null=True, blank=True)
    outbound_order = models.ForeignKey('warehouse_operations.OutboundOrder', on_delete=models.PROTECT, related_name='production_requisitions_outbound_order_id', null=True, blank=True)
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'production_requisitions'
        indexes = [
            models.Index(fields=['production_task', 'status'], name='idx_production_requis_4867b737'),
            models.Index(fields=['requisition_date'], name='idx_production_requis_c4d9690c'),
            models.Index(fields=['source_approval_flag', 'requisition_date'], name='idx_production_requis_e0c06ed8'),
            models.Index(fields=['outbound_order'], name='idx_production_requis_b9f8ffc6'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'requisition_no'], name='uq_production_requisitions_no'),
            models.CheckConstraint(condition=Q(revision__gt=0), name='ck_production_requisi_896a06f3'),
        ]


class ProductionRequisitionLine(BusinessLineSnapshot, FeedingSnapshot, CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    requisition = models.ForeignKey('warehouse_operations.ProductionRequisition', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    feeding_line = models.ForeignKey('warehouse_source_documents.ProductionFeedingLine', on_delete=models.PROTECT, related_name='production_requisition_lines_feeding_line_id')
    source_line_id = models.CharField(max_length=64, null=True, blank=True)
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='production_requisition_lines_balance_id', null=True, blank=True)
    requested_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    prepared_quantity=models.DecimalField(max_digits=20,decimal_places=6,default=0)
    actual_issued_quantity=models.DecimalField(max_digits=20,decimal_places=6,default=0)
    unissued_reason=models.TextField(blank=True,default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'production_requisition_lines'
        indexes = [
            models.Index(fields=['balance'], name='idx_requisition_line_balance'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['requisition', 'line_no'], name='uq_production_requisition_line'),
            models.UniqueConstraint(fields=['requisition', 'source_line_id'], name='uq_production_requisi_c542aed0'),
            models.UniqueConstraint(fields=['requisition', 'feeding_line', 'balance'], name='uq_requisition_feeding_balance'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(requested_quantity__gt=0)), name='ck_requisition_line_values'),
            models.CheckConstraint(condition=Q(prepared_quantity__gte=0,prepared_quantity__lte=F('requested_quantity'),actual_issued_quantity__gte=0,actual_issued_quantity__lte=F('prepared_quantity')),name='ck_requisition_prepared_actual'),
        ]


class ProductionRequisitionEvent(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    command_token = models.UUIDField(null=True, blank=True, unique=True)
    command_signature = models.CharField(max_length=64, blank=True, default='')
    requisition = models.ForeignKey('warehouse_operations.ProductionRequisition', on_delete=models.CASCADE, related_name='events')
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
        db_table = 'production_requisition_events'
        indexes = [
            models.Index(fields=['requisition', 'occurred_at'], name='idx_requisition_events_time'),
        ]
