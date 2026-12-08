from ..shared.serializers import Price
from rest_framework import serializers
from ..shared.serializers import (
    StrictSerializer,
    CommandSerializer,
    ExactDecimal,
    Quantity,
    Money,
)


class PurchaseLineInput(StrictSerializer):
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
    requestedDueDate = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    id = serializers.UUIDField(required=False)
    dispositionId = serializers.UUIDField(required=False, allow_null=True)
    extraStockQuantity = Quantity(min_value=0, default="0")
    unitPrice = Price(min_value=0, max_value=999999999, default="0")
    quantity = Quantity(min_value='0.000001', max_value=999999999)


class HeaderInput(StrictSerializer):
    packaging = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    acceptance = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    companyAddress = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    companyPhone = serializers.CharField(max_length=255, required=False, allow_blank=True)
    companyFax = serializers.CharField(max_length=255, required=False, allow_blank=True)
    companyEmail = serializers.CharField(max_length=255, required=False, allow_blank=True)
    buyerBank = serializers.CharField(max_length=255, required=False, allow_blank=True)
    buyerAccount = serializers.CharField(max_length=255, required=False, allow_blank=True)
    buyerTax = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierBank = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierAccount = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierTax = serializers.CharField(max_length=255, required=False, allow_blank=True)
    signedDate = serializers.CharField(max_length=10, required=False, allow_blank=True)

    def validate_signedDate(self, value):
        return serializers.DateField().run_validation(value).isoformat() if value else ""
    priceTerms = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    quantityTerms = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    confidentialityTerms = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    buyerAgent = serializers.CharField(max_length=255, required=False, allow_blank=True)
    buyerApproval = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierFax = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierPhone = serializers.CharField(max_length=255, required=False, allow_blank=True)
    supplierAgent = serializers.CharField(max_length=255, required=False, allow_blank=True)
    buyerAddress = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
    buyerContact = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    supplierContact = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    supplierAddress = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
    deliveryAddress = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
    settlementTerms = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )
    qualityTerms = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )
    deliveryTerms = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )
    otherTerms = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )
    templateKey = serializers.CharField(max_length=64, required=False)


class PurchaseInput(StrictSerializer):
    ledgerId = serializers.UUIDField()
    kind = serializers.ChoiceField(
        choices=["purchase", "outsource"], default="purchase"
    )
    purpose = serializers.ChoiceField(
        choices=["task", "stock", "independent"], default="task"
    )
    supplierProfileId = serializers.UUIDField(required=False, allow_null=True)
    buyerUserId = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    approverUserId = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    requiredDate = serializers.DateField(required=False, allow_null=True)
    note = serializers.CharField(
        max_length=10000, required=False, allow_blank=True, default=""
    )
    header = HeaderInput(default=dict)
    lines = PurchaseLineInput(many=True, max_length=500)


class PurchaseUpdate(PurchaseInput):
    expectedVersion = serializers.IntegerField(min_value=1)


class OrderDocumentLine(StrictSerializer):
    id = serializers.UUIDField()
    unitPrice = Price(min_value=0, max_value=999999999)
    requestedDueDate = serializers.DateField()
    note = serializers.CharField(max_length=2000, allow_blank=True, default='')


class OrderDocumentUpdate(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=1)
    supplierProfileId = serializers.UUIDField()
    buyerUserId = serializers.CharField(max_length=64)
    note = serializers.CharField(max_length=2000, allow_blank=True, default='')
    lines = OrderDocumentLine(many=True, min_length=1, max_length=500)


class ContractLineNote(StrictSerializer):
    id = serializers.UUIDField()
    note = serializers.CharField(max_length=2000, allow_blank=True)


class ContractDraftUpdate(StrictSerializer):
    expectedVersion = serializers.IntegerField(min_value=1)
    approverUserId = serializers.CharField(max_length=64, allow_blank=True)
    header = HeaderInput()
    lineNotes = ContractLineNote(many=True, max_length=500, required=False)


class AllocationInput(StrictSerializer):
    orderLineId = serializers.UUIDField()
    taskId = serializers.UUIDField()
    taskProductId = serializers.UUIDField()
    dispositionId = serializers.UUIDField(required=False, allow_null=True)
    quantity = Quantity(min_value='0.000001')
    allocationKind = serializers.ChoiceField(
        choices=["task", "extra_stock"], default="task"
    )


class AllocationsInput(CommandSerializer):
    items = AllocationInput(many=True, max_length=1000)


class ContractCommand(CommandSerializer):
    contractId = serializers.UUIDField()


class ContractReview(ContractCommand):
    decision = serializers.ChoiceField(choices=["approve", "return"])
    note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )


class FollowupInput(CommandSerializer):
    orderLineId = serializers.UUIDField()
    expectedArrivalDate = serializers.DateField(
        required=False, allow_null=True, default=None
    )
    nextFollowupDate = serializers.DateField(
        required=False, allow_null=True, default=None
    )
    delayReason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )


class ReturnInput(CommandSerializer):
    orderLineId = serializers.UUIDField()
    quantity = Quantity(min_value='0.000001')
    reason = serializers.CharField(max_length=255)
    issueDescription = serializers.CharField(
        max_length=2000, allow_blank=True, default=""
    )


class ReturnLogistics(CommandSerializer):
    transport = serializers.ChoiceField(
        choices=["carrier", "supplier_pickup", "self_delivery"]
    )
    carrier = serializers.CharField(
        max_length=160, required=False, allow_blank=True, default=""
    )
    trackingNumber = serializers.CharField(
        max_length=160, required=False, allow_blank=True, default=""
    )
    handoverContact = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    handoverPhone = serializers.CharField(
        max_length=100, required=False, allow_blank=True, default=""
    )
    returnAddress = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    freightAmount = Money(min_value=0, required=False, allow_null=True)
    freightBearer = serializers.CharField(
        max_length=64, required=False, allow_blank=True, default=""
    )
    logisticsNote = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    shippedAt = serializers.DateTimeField(required=False, allow_null=True, default=None)

    def validate(self, attrs):
        if attrs["shippedAt"]:
            if attrs["transport"] == "carrier" and not (
                attrs["carrier"] and attrs["trackingNumber"]
            ):
                raise serializers.ValidationError("物流寄回须填写物流公司和单号")
            if attrs["transport"] != "carrier" and not (
                attrs["handoverContact"] and attrs["handoverPhone"]
            ):
                raise serializers.ValidationError("交接须填写联系人和电话")
        return attrs


class ReturnResult(CommandSerializer):
    method = serializers.ChoiceField(
        choices=["refund", "resend", "exchange", "repair", "discount_accept"]
    )
    note = serializers.CharField(max_length=2000)
    close = serializers.BooleanField(default=False)
    expectedRefundAmount = Money(min_value=0, required=False, allow_null=True)
    warehouseFeedbackId = serializers.UUIDField(required=False, allow_null=True)
