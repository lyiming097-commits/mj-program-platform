from rest_framework import serializers as s

from ..shared.serializers import CommandSerializer, ExactDecimal, Money, StrictSerializer


class RelationQuery(StrictSerializer):
    ledgerId = s.UUIDField(required=False)
    supplierId = s.UUIDField(required=False)
    startDate = s.DateField(required=False)
    endDate = s.DateField(required=False)
    status = s.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs.get("startDate") and attrs.get("endDate") and attrs["startDate"] > attrs["endDate"]:
            raise s.ValidationError({"endDate": "结束日期不能早于开始日期"})
        # Accepted for old clients; relation reads always cover all ledgers.
        attrs.pop("ledgerId", None)
        return attrs


class SettlementDefaultInput(CommandSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    ledgerId = s.UUIDField(required=False)
    settlementMethod = s.CharField(max_length=100, allow_blank=True, default="")
    settlementTerms = s.CharField(max_length=255, allow_blank=True, default="")
    paymentMethod = s.CharField(max_length=100, allow_blank=True, default="")
    note = s.CharField(max_length=4000, allow_blank=True, default="")


class AgreementInput(CommandSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1, required=False, default=1)
    ledgerId = s.UUIDField(required=False)
    supplierId = s.UUIDField()
    agreementType = s.ChoiceField(choices=["rebate", "discount", "gift", "other"])
    metric = s.ChoiceField(choices=["amount", "quantity"])
    thresholdAmount = Money(required=False, allow_null=True)
    thresholdQuantity = ExactDecimal(required=False, allow_null=True)
    itemName = s.CharField(max_length=255, allow_blank=True, default="")
    itemCode = s.CharField(max_length=128, allow_blank=True, default="")
    model = s.CharField(max_length=500, allow_blank=True, default="")
    unit = s.CharField(max_length=32, allow_blank=True, default="")
    returnAmount = Money(required=False, allow_null=True)
    fulfillmentMethod = s.CharField(max_length=100, allow_blank=True, default="")
    effectiveFrom = s.DateField()
    effectiveTo = s.DateField()
    ownerUserId = s.CharField(max_length=64, allow_blank=True, default="")
    basis = s.CharField(max_length=4000, allow_blank=True, default="")


class AgreementPatchInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    agreementType = s.ChoiceField(choices=["rebate", "discount", "gift", "other"], required=False)
    metric = s.ChoiceField(choices=["amount", "quantity"], required=False)
    thresholdAmount = Money(required=False, allow_null=True)
    thresholdQuantity = ExactDecimal(required=False, allow_null=True)
    itemName = s.CharField(max_length=255, required=False, allow_blank=True)
    itemCode = s.CharField(max_length=128, required=False, allow_blank=True)
    model = s.CharField(max_length=500, required=False, allow_blank=True)
    unit = s.CharField(max_length=32, required=False, allow_blank=True)
    returnAmount = Money(required=False, allow_null=True)
    fulfillmentMethod = s.CharField(max_length=100, required=False, allow_blank=True)
    effectiveFrom = s.DateField(required=False)
    effectiveTo = s.DateField(required=False)
    ownerUserId = s.CharField(max_length=64, required=False, allow_blank=True)
    basis = s.CharField(max_length=4000, required=False, allow_blank=True)


class AgreementRequestInput(CommandSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)


class AgreementCloseInput(CommandSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    reason = s.CharField(max_length=4000)
