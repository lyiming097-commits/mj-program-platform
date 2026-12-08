from django.db import models
from django.db.models import Q
from ..companies.models import CompanyOwned, CompanyRelated


class PurchaseReturn(CompanyOwned):
    document_no = models.CharField(max_length=64)
    purchase_order = models.ForeignKey('warehouse_source_documents.PurchaseOrder', on_delete=models.PROTECT, related_name='returns')
    original_inbound = models.ForeignKey('warehouse_operations.InboundOrder', on_delete=models.PROTECT, related_name='purchase_returns')
    return_type = models.CharField(max_length=16, choices=[('未入库不合格','未入库不合格'),('入库后退货','入库后退货')])
    status = models.CharField(max_length=16, default='待下推')
    document_date = models.DateField()
    owner_name = models.CharField(max_length=128)
    note = models.TextField(blank=True, default='')
    total_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    creation_token = models.UUIDField()
    creation_signature = models.CharField(max_length=64)
    handoff_token = models.UUIDField(null=True, blank=True)
    return_token = models.UUIDField(null=True, blank=True)
    outbound_order = models.OneToOneField('warehouse_operations.OutboundOrder', on_delete=models.PROTECT, null=True, blank=True, related_name='purchase_return')
    created_by_id = models.CharField(max_length=64)
    created_by_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'purchase_returns'
        constraints = [
            models.UniqueConstraint(fields=['company','document_no'], name='uq_purchase_return_no'),
            models.UniqueConstraint(fields=['company','creation_token'], name='uq_purchase_return_token'),
            models.CheckConstraint(condition=Q(total_quantity__gt=0), name='ck_purchase_return_quantity'),
        ]


class PurchaseReturnLine(CompanyRelated):
    purchase_return = models.ForeignKey(PurchaseReturn, on_delete=models.CASCADE, related_name='lines')
    original_inbound_line = models.ForeignKey('warehouse_operations.InboundOrderLine', on_delete=models.PROTECT, related_name='purchase_return_lines')
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, null=True, blank=True)
    quantity = models.DecimalField(max_digits=20, decimal_places=6)

    class Meta:
        db_table = 'purchase_return_lines'
        constraints = [
            models.UniqueConstraint(fields=['purchase_return','original_inbound_line'], name='uq_purchase_return_original'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='ck_purchase_return_line_qty'),
        ]


class PurchaseReturnEvent(CompanyRelated):
    command_token = models.UUIDField(null=True, blank=True, unique=True)
    command_signature = models.CharField(max_length=64, blank=True, default='')
    purchase_return = models.ForeignKey(PurchaseReturn, on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=32)
    from_status = models.CharField(max_length=16, blank=True, default='')
    to_status = models.CharField(max_length=16)
    occurred_at = models.DateTimeField()
    actor_user_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=128)
    effective_user_id = models.CharField(max_length=64, blank=True, default='')
    effective_user_name = models.CharField(max_length=128, blank=True, default='')
    text = models.TextField()

    class Meta:
        db_table = 'purchase_return_events'
