from rest_framework import serializers as s
from .serializers import StrictSerializer, Quantity


class Envelope(StrictSerializer):
    kind = s.ChoiceField(
        choices=[
            "ledger",
            "supplier",
            "supplierProfile",
            "series",
            "product",
            "item",
            "inventory",
            "production",
            "warehouse",
        ]
    )
    key = s.CharField(max_length=255)
    revision = s.IntegerField(min_value=1, max_value=9223372036854775807)
    payload = s.JSONField()


class Identity(StrictSerializer):
    id = s.UUIDField()


class LedgerInput(Identity):
    code = s.CharField(max_length=64)
    subjectId = s.CharField(max_length=128)
    enabled = s.BooleanField(default=True)


class SupplierInput(Identity):
    code = s.CharField(max_length=64)
    name = s.CharField(max_length=255)
    externalSupplierId = s.CharField(max_length=128, allow_blank=True, default="")
    contactName = s.CharField(max_length=100, allow_blank=True, default="")
    contactPhone = s.CharField(max_length=100, allow_blank=True, default="")
    address = s.CharField(max_length=2000, allow_blank=True, default="")
    taxNumber = s.CharField(max_length=80, allow_blank=True, default="")


class SupplierProfileInput(Identity):
    ledgerId = s.UUIDField(required=False)
    supplierId = s.UUIDField()
    cooperationStatus = s.CharField(max_length=64, default="合作中")
    settlementSnapshot = s.JSONField(default=dict)


class SeriesInput(Identity):
    code = s.CharField(max_length=64)
    name = s.CharField(max_length=255)
    enabled = s.BooleanField(default=True)


class ProductInput(Identity):
    seriesId = s.UUIDField(allow_null=True, default=None)
    name = s.CharField(max_length=255)
    enabled = s.BooleanField(default=True)


class ItemInput(Identity):
    code = s.CharField(max_length=128)
    name = s.CharField(max_length=255)
    unit = s.CharField(max_length=32)
    seriesId = s.UUIDField(allow_null=True, default=None)
    catalogProductId = s.UUIDField(allow_null=True, default=None)
    externalItemId = s.CharField(max_length=128, allow_blank=True, default="")
    model = s.CharField(max_length=500, allow_blank=True, default="")
    brand = s.CharField(max_length=100, allow_blank=True, default="")
    specification = s.CharField(max_length=5000, allow_blank=True, default="")
    kind = s.ChoiceField(choices=["finished", "semi_finished", "material"])
    defaultSupply = s.ChoiceField(choices=["buy", "make", "outsource"])
    enabled = s.BooleanField(default=True)


class InventoryInput(StrictSerializer):
    ledgerId = s.UUIDField()
    itemId = s.UUIDField()
    sourceApp = s.CharField(max_length=100)
    warehouseExternalId = s.CharField(max_length=128)
    warehouseName = s.CharField(max_length=255)
    qualifiedOnHand = Quantity(min_value=0)
    reservedQuantity = Quantity(min_value=0, default="0")
    pendingInspectionQuantity = Quantity(min_value=0, default="0")
    asOf = s.DateTimeField()


class ProductionLineInput(StrictSerializer):
    lineId = s.UUIDField()
    completedQuantity = Quantity(min_value=0)


class ProductionInput(Identity):
    status = s.ChoiceField(
        choices=["issued", "running", "paused", "completed", "cancelled"]
    )
    workshopId = s.CharField(max_length=128, allow_null=True, default=None)
    asOf = s.DateTimeField()
    lines = ProductionLineInput(many=True, min_length=1, max_length=1000)


class WarehouseInput(StrictSerializer):
    ledgerId = s.UUIDField()
    kind = s.ChoiceField(
        choices=["purchase_receipt", "production_receipt", "finished_issue"],
        default="purchase_receipt",
    )
    orderLineId = s.UUIDField(required=False, allow_null=True)
    productionLineId = s.UUIDField(required=False, allow_null=True)
    taskId = s.UUIDField(required=False, allow_null=True)
    sourceApp = s.CharField(max_length=100)
    externalId = s.CharField(max_length=160)
    receivedQuantity = Quantity(min_value=0)
    inspectedQuantity = Quantity(min_value=0)
    qualifiedQuantity = Quantity(min_value=0)
    abnormalQuantity = Quantity(min_value=0)
    status = s.ChoiceField(
        choices=["pending", "accepted", "partial", "completed", "rejected"]
    )
    asOf = s.DateTimeField()

    def validate(self, attrs):
        target = {
            "purchase_receipt": "orderLineId",
            "production_receipt": "productionLineId",
            "finished_issue": "taskId",
        }[attrs["kind"]]
        if (
            not attrs.get(target)
            or sum(
                bool(attrs.get(x))
                for x in ["orderLineId", "productionLineId", "taskId"]
            )
            != 1
        ):
            raise s.ValidationError("仓库快照须选择与 kind 对应的唯一对象")
        return attrs


PAYLOADS = {
    "ledger": LedgerInput,
    "supplier": SupplierInput,
    "supplierProfile": SupplierProfileInput,
    "series": SeriesInput,
    "product": ProductInput,
    "item": ItemInput,
    "inventory": InventoryInput,
    "production": ProductionInput,
    "warehouse": WarehouseInput,
}
