from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, stock_quantity as qty, ref
from .warehouse_models import WarehouseInventoryFact, WarehouseMaterialThreshold  # noqa: F401


class InventorySnapshot(LedgerRecord):
    item = ref("Item", related_name="inventory_snapshots")
    source_app = models.CharField(max_length=100)
    warehouse_external_id = models.CharField(max_length=128)
    warehouse_name = models.CharField(max_length=255)
    source_revision = models.PositiveBigIntegerField()
    qualified_on_hand = models.DecimalField(max_digits=22, decimal_places=6)
    reserved_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    business_reserved_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    available_quantity = models.DecimalField(max_digits=22, decimal_places=6, null=True)
    pending_inspection_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    as_of = models.DateTimeField()
    is_current = models.BooleanField(default=True)

    class Meta(LedgerRecord.Meta):
        db_table = "inventory_snapshots"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=[
                    "ledger",
                    "item",
                    "source_app",
                    "warehouse_external_id",
                    "source_revision",
                ],
                name="inventory_snapshot_unique",
            ),
            models.UniqueConstraint(
                fields=["ledger", "item", "source_app", "warehouse_external_id"],
                condition=Q(is_current=True),
                name="inventory_current_unique",
            ),
            models.CheckConstraint(
                condition=Q(
                    qualified_on_hand__gte=0,
                    reserved_quantity__gte=0,
                    pending_inspection_quantity__gte=0,
                ),
                name="inventory_quantity_nonnegative",
            ),
        ]


class InventoryReservation(LedgerRecord):
    warehouse_reservation = ref('WarehouseReservationOwner', null=True)
    disposition = ref("MaterialDisposition", related_name="reservations")
    inventory_snapshot = ref("InventorySnapshot", null=True)
    warehouse_fact = ref('WarehouseInventoryFact', null=True)
    quantity = qty()
    status = models.CharField(max_length=32, default="planned")

    class Meta(LedgerRecord.Meta):
        db_table = "inventory_reservations"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["disposition", "inventory_snapshot"], name="reservation_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="reservation_quantity_positive"
            ),
            models.CheckConstraint(condition=Q(inventory_snapshot__isnull=False) | Q(warehouse_fact__isnull=False), name='reservation_has_stock'),
            models.UniqueConstraint(fields=['disposition', 'warehouse_fact'], condition=Q(status='planned'), name='reservation_warehouse_fact'),
        ]


class InventoryTransferRequest(LedgerRecord):
    warehouse_reservation = ref('WarehouseReservationOwner', null=True)
    disposition = ref("MaterialDisposition", related_name="transfers")
    source_snapshot = ref("InventorySnapshot", null=True)
    warehouse_fact = ref('WarehouseInventoryFact', null=True)
    target_ledger = ref("Ledger", related_name="+")
    item = ref("Item")
    quantity = qty()
    status = models.CharField(max_length=32, default="planned")
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "inventory_transfer_requests"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["disposition"], condition=Q(status='planned'), name="transfer_disposition_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0) & ~Q(target_ledger=F("ledger")),
                name="transfer_quantity_ledger_valid",
            ),
            models.CheckConstraint(condition=Q(source_snapshot__isnull=False) | Q(warehouse_fact__isnull=False), name='transfer_has_stock'),
        ]


class InventoryPolicy(LedgerRecord):
    item = ref("Item")
    # Historical value only. Runtime safety stock comes from WarehouseMaterialThreshold.
    safety_quantity = qty(0)
    target_quantity = qty(null=True)
    replenishment_days = models.PositiveIntegerField(default=0)
    daily_consumption = qty(0)
    default_supply = models.CharField(max_length=16, default="buy")

    class Meta(LedgerRecord.Meta):
        db_table = "inventory_policies"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "item"], name="inventory_policy_unique"
            ),
            models.CheckConstraint(
                condition=Q(safety_quantity__gte=0, daily_consumption__gte=0),
                name="policy_quantity_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(target_quantity__isnull=True)
                | Q(target_quantity__gte=0),
                name="policy_target_valid",
            ),
        ]


class StockConfirmation(LedgerRecord):
    policy = ref("InventoryPolicy", related_name="confirmations")
    source_signature = models.CharField(max_length=128)
    document = ref("DemandDocument")

    class Meta(LedgerRecord.Meta):
        db_table = "stock_confirmations"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["policy", "source_signature"], name="stock_confirmation_unique"
            )
        ]

from .stock_models import WarehouseStockSnapshot, WarehouseStockRow, WarehouseStockPosition, WarehouseStockRefresh, WarehouseStockState  # noqa: F401,E402
