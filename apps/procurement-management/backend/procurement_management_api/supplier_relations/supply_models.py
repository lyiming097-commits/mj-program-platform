"""Supply capabilities are shared by every procurement ledger."""
from ..shared.models import price
from django.db import models
from django.db.models import Q

from ..shared.models import Record, quantity, ref


class SupplierSupply(Record):
    KINDS = [("purchase", "普通供货"), ("outsource", "委外加工")]
    SOURCES = [("manual", "人工维护"), ("history", "历史初始化"), ("order", "下单自动补充"), ("import", "供应商物料导入")]
    supplier = ref("Supplier", related_name="supply_relations")
    item = ref("Item", null=True, related_name="supplier_relations")
    source_item_code = models.CharField(max_length=128, blank=True, default="")
    source_item_name = models.CharField(max_length=255, blank=True, default="")
    source_model = models.CharField(max_length=500, blank=True, default="")
    source_unit = models.CharField(max_length=32, blank=True, default="")
    reference_price = price(null=True)
    reference_price_date = models.DateField(null=True)
    reference_price_source = models.CharField(max_length=16, blank=True, default="")
    reference_price_conflict = models.BooleanField(default=False)
    import_batch_id = models.UUIDField(null=True, db_index=True)
    source_snapshot = models.JSONField(default=dict)
    kind = models.CharField(max_length=16, choices=KINDS)
    enabled = models.BooleanField(default=True)
    is_preferred = models.BooleanField(default=False)
    note = models.TextField(blank=True, default="")
    source = models.CharField(max_length=16, choices=SOURCES, default="manual")

    class Meta(Record.Meta):
        db_table = "supplier_supplies"
        constraints = [
            models.UniqueConstraint(fields=["supplier", "item", "kind"], name="supplier_supply_unique"),
            models.UniqueConstraint(fields=["supplier", "source_item_code", "source_unit", "kind"], condition=~Q(source_item_code=""), name="supplier_supply_source_unique"),
            models.UniqueConstraint(fields=["item", "kind"], condition=Q(enabled=True, is_preferred=True), name="supplier_supply_preferred_unique"),
            models.CheckConstraint(condition=Q(is_preferred=False) | Q(enabled=True), name="supplier_supply_preferred_enabled"),
            models.CheckConstraint(condition=Q(kind__in=["purchase", "outsource"]), name="supplier_supply_kind_valid"),
            models.CheckConstraint(condition=Q(item__isnull=False) | (~Q(source_item_code="") & ~Q(source_item_name="") & ~Q(source_unit="")), name="supplier_supply_pending_identity"),
            models.CheckConstraint(condition=Q(is_preferred=False) | Q(item__isnull=False), name="supplier_supply_preferred_linked"),
            models.CheckConstraint(condition=Q(reference_price__isnull=True) | Q(reference_price__gte=0), name="supplier_supply_price_nonnegative"),
            models.CheckConstraint(condition=Q(reference_price__isnull=False) | Q(reference_price_date__isnull=True), name="supplier_supply_price_date_valid"),
        ]


class SupplierSupplyCommand(Record):
    operation_id = models.UUIDField(unique=True)
    signature = models.CharField(max_length=128)
    result = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "supplier_supply_commands"
