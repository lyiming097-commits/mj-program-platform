from ..shared.serializers import Price
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity, ExactDecimal


class MakingLine(StrictSerializer):
    prePurchaseId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    quantity = Quantity(min_value="0.000001", max_value=999999999)
    unitPrice = Price(min_value=0, max_value=999999999)
    requiredDate = s.DateField()


class MakingInput(StrictSerializer):
    kind = s.ChoiceField(choices=["purchase", "outsource"], default="purchase")
    ledgerId = s.UUIDField()
    operationId = s.UUIDField()
    supplierProfileId = s.UUIDField()
    buyerUserId = s.CharField(max_length=64)
    approverUserId = s.CharField(max_length=64, allow_blank=True, default="")
    note = s.CharField(max_length=10000, allow_blank=True, default="")
    items = MakingLine(many=True, min_length=1, max_length=1000)
    previewSignature = s.CharField(max_length=64, allow_blank=True, default="")


class BalanceInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    taskQuantity = Quantity(min_value=0)
    extraQuantity = Quantity(min_value=0)
    cancel = s.BooleanField(default=False)
    note = s.CharField(max_length=4000)


class TransferInput(StrictSerializer):
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    purchaserUserId = s.CharField(max_length=64)
    reason = s.CharField(max_length=4000, allow_blank=False, trim_whitespace=True)


class CancelMadeInput(StrictSerializer):
    materialRuleVersion = s.CharField(max_length=64, allow_blank=True, required=False)
    receivers = s.DictField(child=s.CharField(max_length=64), default=dict)
    operationId = s.UUIDField()
    expectedVersion = s.IntegerField(min_value=1)
    note = s.CharField(max_length=4000)
