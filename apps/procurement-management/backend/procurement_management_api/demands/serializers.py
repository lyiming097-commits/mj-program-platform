from ..shared.serializers import Price
from rest_framework import serializers
from ..shared.serializers import StrictSerializer, Quantity


class DemandLineInput(StrictSerializer):
    executionMode = serializers.ChoiceField(choices=["product_flow", "direct_purchase"], required=False)
    entrySource = serializers.ChoiceField(choices=["catalog", "manual"], required=False)
    isCustom = serializers.BooleanField(default=False)
    customRequirements = serializers.DictField(
        child=serializers.CharField(max_length=2000, allow_blank=True),
        default=dict,
    )
    itemId = serializers.UUIDField(required=False, allow_null=True)
    itemCode = serializers.CharField(
        max_length=128, required=False, allow_blank=True, default=""
    )
    itemName = serializers.CharField(max_length=255)
    model = serializers.CharField(
        max_length=500, required=False, allow_blank=True, default=""
    )
    brand = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    unit = serializers.CharField(max_length=32)
    quantity = Quantity(min_value='0.000001')
    unitPrice = Price(min_value=0, required=False, allow_null=True, default=None)
    requestedDueDate = serializers.DateField(required=False, allow_null=True)
    preferredSupplierId = serializers.UUIDField(required=False, allow_null=True)
    supply = serializers.ChoiceField(
        choices=["buy", "make", "outsource"], default="buy"
    )
    itemCategory = serializers.ChoiceField(
        choices=["finished", "semi_finished", "material"], default="finished"
    )
    materialAttribute = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    salesType = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    shippingMethod = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    labelContent = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=5000
    )
    customizationContent = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=10000
    )
    note = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=2000
    )

    def validate_customRequirements(self, value):
        if len(value) > 20:
            raise serializers.ValidationError("定制要求不能超过 20 项")
        return value


class DemandInput(StrictSerializer):
    executionMode = serializers.ChoiceField(choices=["product_flow", "direct_purchase"], required=False)
    submissionId = serializers.UUIDField(required=False)
    ledgerId = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=["internal", "stock", "purchase"])
    title = serializers.CharField(max_length=255)
    requesterUserId = serializers.CharField(max_length=64)
    handlerUserId = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    departmentId = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    requestedDueDate = serializers.DateField()
    demandType = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    materialType = serializers.CharField(max_length=100, required=False, allow_blank=True)
    intendedSupplier = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    requestedBuyerUserId = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    detailMode = serializers.ChoiceField(choices=["table", "remark"], required=False)
    detailTemplateKey = serializers.CharField(max_length=64, required=False)
    detailRemark = serializers.CharField(
        max_length=10000, required=False, allow_blank=True, default=""
    )
    customerName = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    note = serializers.CharField(
        max_length=10000, required=False, allow_blank=True, default=""
    )
    correctionNote = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    duplicateStockConfirmed = serializers.BooleanField(default=False)
    relatedTaskId = serializers.UUIDField(required=False, allow_null=True)
    lines = DemandLineInput(many=True, max_length=500)

    def validate(self, attrs):
        remark = attrs["kind"] == "purchase" and attrs.get("detailMode") == "remark"
        if remark and not attrs["detailRemark"]:
            raise serializers.ValidationError({"detailRemark": "请填写采购明细备注"})
        if not remark and not attrs["lines"]:
            raise serializers.ValidationError({"lines": "至少填写一条需求明细"})
        if attrs["kind"] == "purchase" and not all(
            attrs.get(k) for k in ["departmentId", "demandType", "materialType"]
        ):
            raise serializers.ValidationError("采购需求须填写部门、需求类型和物料类型")
        if attrs["kind"] == "stock" and not attrs["note"]:
            raise serializers.ValidationError({"note": "请填写备库原因或生产要求"})
        return attrs


class DemandUpdate(DemandInput):
    expectedVersion = serializers.IntegerField(min_value=1)
