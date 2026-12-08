from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from ..application.errors import DomainError


class ImmutableLedgerQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise DomainError("库存流水不可修改", code="LEDGER_IMMUTABLE", status_code=409)

    def delete(self):
        raise DomainError("库存流水不可删除", code="LEDGER_IMMUTABLE", status_code=409)


def single_source_condition():
    fields=["inbound_order_line","outbound_order_line","transfer_order_line","adjustment_line","count_line","initial_import_row"]
    all_null=Q(**{field+"__isnull":True for field in fields})
    condition=Q(quantity_delta=0,source_document_type="inventory_balance") & all_null
    for selected in fields:
        condition |= Q(**{field+"__isnull":field!=selected for field in fields})
    return condition


class InventoryLedgerEntry(CompanyRelated):
    objects = ImmutableLedgerQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise DomainError("库存流水不可修改", code="LEDGER_IMMUTABLE", status_code=409)
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise DomainError("库存流水不可删除", code="LEDGER_IMMUTABLE", status_code=409)

    id = models.BigAutoField(primary_key=True)
    balance = models.ForeignKey('warehouse_inventory.InventoryBalance', on_delete=models.PROTECT, related_name='inventory_ledger_entries_balance_id')
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='inventory_ledger_entries_material_id')
    lot = models.ForeignKey('warehouse_inventory.InventoryLot', on_delete=models.PROTECT, related_name='inventory_ledger_entries_lot_id')
    warehouse = models.ForeignKey('warehouse_master_data.Warehouse', on_delete=models.PROTECT, related_name='inventory_ledger_entries_warehouse_id')
    location = models.ForeignKey('warehouse_master_data.WarehouseLocation', on_delete=models.PROTECT, related_name='inventory_ledger_entries_location_id')
    movement_type = models.CharField(max_length=32, blank=True)
    quantity_delta = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    locked_quantity_delta = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    on_hand_after = models.DecimalField(max_digits=20, decimal_places=6)
    locked_after = models.DecimalField(max_digits=20, decimal_places=6)
    unit_cost = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    zero_cost_confirmed = models.BooleanField(default=False)
    fiscal_year = models.IntegerField(null=True, blank=True)
    fiscal_period = models.IntegerField(null=True, blank=True)
    source_transaction_type = models.CharField(max_length=64, null=True, blank=True)
    planning_tracking_no = models.CharField(max_length=64, null=True, blank=True)
    source_document_type = models.CharField(max_length=32, blank=True)
    source_document_no = models.CharField(max_length=64, blank=True)
    inbound_order_line = models.ForeignKey('warehouse_operations.InboundOrderLine', on_delete=models.PROTECT, related_name='inventory_ledger_entries_inbound_order_line_id', null=True, blank=True)
    outbound_order_line = models.ForeignKey('warehouse_operations.OutboundOrderLine', on_delete=models.PROTECT, related_name='inventory_ledger_entries_outbound_order_line_id', null=True, blank=True)
    transfer_order_line = models.ForeignKey('warehouse_operations.TransferOrderLine', on_delete=models.PROTECT, related_name='inventory_ledger_entries_transfer_order_line_id', null=True, blank=True)
    adjustment_line = models.ForeignKey('warehouse_inventory.InventoryAdjustmentLine', on_delete=models.PROTECT, related_name='inventory_ledger_entries_adjustment_line_id', null=True, blank=True)
    count_line = models.ForeignKey('warehouse_operations.InventoryCountLine', on_delete=models.PROTECT, related_name='inventory_ledger_entries_count_line_id', null=True, blank=True)
    initial_import_row = models.ForeignKey('warehouse_inventory.InitialStockImportRow', on_delete=models.PROTECT, related_name='inventory_ledger_entries_initial_import_row_id', null=True, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    actor_user_id = models.CharField(max_length=64, blank=True, default='')
    actor_name = models.CharField(max_length=128, blank=True, default='')
    reason = models.TextField(blank=True, default='')
    idempotency_key = models.CharField(max_length=128, null=True, blank=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    effective_user_id = models.CharField(max_length=64, blank=True, default="")
    effective_user_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = 'inventory_ledger_entries'
        indexes = [
            models.Index(fields=['occurred_at'], name='idx_inventory_ledger_time'),
            models.Index(fields=['fiscal_year', 'fiscal_period', 'occurred_at'], name='idx_inventory_ledger__9415d837'),
            models.Index(fields=['planning_tracking_no', 'occurred_at'], name='idx_inventory_ledger__1ab1d447'),
            models.Index(fields=['balance', 'occurred_at'], name='idx_inventory_ledger__97904700'),
            models.Index(fields=['source_document_type', 'source_document_no'], name='idx_inventory_ledger_source'),
            models.Index(fields=['material'], name='idx_inventory_ledger_material'),
        ]
        constraints = [
            models.CheckConstraint(condition=single_source_condition(), name="ck_inventory_ledger_source"),
            models.CheckConstraint(condition=(~Q(quantity_delta=0) | ~Q(locked_quantity_delta=0)), name='ck_inventory_ledger_has_delta'),
            models.CheckConstraint(condition=Q(on_hand_after__gte=0), name='ck_inventory_ledger_on_hand'),
            models.CheckConstraint(condition=(Q(locked_after__gte=0) & Q(locked_after__lte=F('on_hand_after'))), name='ck_inventory_ledger_lock_after'),
            models.CheckConstraint(condition=((Q(fiscal_year__isnull=True) & Q(fiscal_period__isnull=True)) | (Q(fiscal_year__isnull=False) & (Q(fiscal_period__isnull=False) & (Q(fiscal_year__gt=0) & Q(fiscal_period__gt=0))))), name='ck_inventory_ledger_f_5253e435'),
        ]
