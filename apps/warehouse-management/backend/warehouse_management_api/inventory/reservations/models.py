from django.db import models
from django.db.models import F, Q


class StockReservationCommand(models.Model):
    id = models.UUIDField(primary_key=True)
    ledger_id = models.UUIDField()
    signature = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='prepared')
    result = models.JSONField(default=dict)
    effective_user_id = models.CharField(max_length=64)
    actor_user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'warehouse_inventory'
        db_table = 'stock_reservation_commands'


class StockReservation(models.Model):
    command = models.ForeignKey(StockReservationCommand, on_delete=models.PROTECT, related_name='reservations')
    ledger_id = models.UUIDField()
    company = models.ForeignKey('warehouse_companies.WarehouseCompany', on_delete=models.PROTECT)
    owner_key = models.CharField(max_length=160)
    purpose = models.CharField(max_length=24, default='direct')
    task_id = models.UUIDField()
    product_id = models.UUIDField()
    task_number = models.CharField(max_length=128, blank=True)
    split_key = models.CharField(max_length=128, blank=True)
    source_signature = models.CharField(max_length=64)
    revision = models.PositiveBigIntegerField(default=1)
    status = models.CharField(max_length=24, default='prepared')
    cancel_requested = models.BooleanField(default=False)
    frozen_by = models.ForeignKey(StockReservationCommand, on_delete=models.PROTECT, null=True, related_name='frozen_reservations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'warehouse_inventory'
        db_table = 'stock_reservations'
        constraints = [models.UniqueConstraint(fields=['ledger_id', 'owner_key', 'revision'], name='uq_stock_reservation_owner_rev')]
        indexes = [models.Index(fields=['ledger_id', 'owner_key'], name='idx_reservation_owner')]


class StockReservationAllocation(models.Model):
    reservation = models.ForeignKey(StockReservation, on_delete=models.PROTECT, related_name='allocations')
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='business_reservations')
    quantity = models.DecimalField(max_digits=20, decimal_places=6)
    consumed_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    released_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    held_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    outbound_line = models.OneToOneField('warehouse_operations.OutboundOrderLine', on_delete=models.PROTECT, null=True, related_name='stock_reservation_allocation')
    legacy_outbound_line = models.ForeignKey('warehouse_operations.OutboundOrderLine', on_delete=models.PROTECT, null=True, related_name='converted_reservation_allocations')
    transfer_line = models.OneToOneField('warehouse_operations.TransferOrderLine', on_delete=models.PROTECT, null=True, related_name='stock_reservation_allocation')
    parent = models.ForeignKey('self', on_delete=models.PROTECT, null=True, related_name='destination_allocations')

    @property
    def remaining(self):
        return self.quantity - self.consumed_quantity - self.released_quantity

    class Meta:
        app_label = 'warehouse_inventory'
        db_table = 'stock_reservation_allocations'
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0, consumed_quantity__gte=0, released_quantity__gte=0)
                & Q(quantity__gte=F('consumed_quantity') + F('released_quantity')), name='ck_reservation_allocation_qty'),
            models.CheckConstraint(condition=Q(held_quantity__gte=0) & Q(held_quantity__lte=F('quantity') - F('consumed_quantity') - F('released_quantity')), name='ck_reservation_held_qty'),
            models.CheckConstraint(condition=~(Q(outbound_line__isnull=False) & Q(transfer_line__isnull=False)), name='ck_reservation_one_document'),
        ]


class StockReservationEvent(models.Model):
    reservation = models.ForeignKey(StockReservation, on_delete=models.PROTECT, related_name='events')
    allocation = models.ForeignKey(StockReservationAllocation, on_delete=models.PROTECT, null=True)
    event_type = models.CharField(max_length=24)
    quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    effective_user_id = models.CharField(max_length=64)
    actor_user_id = models.CharField(max_length=64)
    text = models.TextField(blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'warehouse_inventory'
        db_table = 'stock_reservation_events'


class ReservationRequisitionBinding(models.Model):
    """One physical hold may feed several tasks and several partial issues."""
    allocation = models.ForeignKey(StockReservationAllocation, on_delete=models.PROTECT, related_name='requisition_bindings')
    requisition_line = models.ForeignKey('warehouse_operations.ProductionRequisitionLine', on_delete=models.PROTECT, related_name='reservation_bindings')
    quantity = models.DecimalField(max_digits=20, decimal_places=6)
    consumed_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    released_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)

    @property
    def remaining(self):
        return self.quantity - self.consumed_quantity - self.released_quantity

    class Meta:
        app_label = 'warehouse_inventory'
        db_table = 'reservation_requisition_bindings'
        constraints = [
            models.UniqueConstraint(fields=['allocation', 'requisition_line'], name='uq_reservation_requisition'),
            models.CheckConstraint(condition=Q(quantity__gt=0, consumed_quantity__gte=0, released_quantity__gte=0)
                & Q(quantity__gte=F('consumed_quantity') + F('released_quantity')), name='ck_reservation_requisition_qty'),
        ]
