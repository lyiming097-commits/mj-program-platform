from rest_framework import serializers
from ..shared.serializers import StrictSerializer, CommandSerializer, Quantity


class PolicyInput(StrictSerializer):
    ledgerId = serializers.UUIDField()
    itemId = serializers.UUIDField()
    safetyQuantity = Quantity(read_only=True)
    targetQuantity = Quantity(min_value=0, allow_null=True, default=None)
    replenishmentDays = serializers.IntegerField(min_value=0, max_value=3650, default=0)
    dailyConsumption = Quantity(min_value=0, default="0")
    defaultSupply = serializers.ChoiceField(choices=["buy", "make"], default="buy")


class PolicyUpdate(PolicyInput):
    expectedVersion = serializers.IntegerField(min_value=1)


class StockInput(CommandSerializer):
    quantity = Quantity(min_value=1, max_value=100000000)
    requestedDueDate = serializers.DateField()
    note = serializers.CharField(max_length=2000)
    duplicateStockConfirmed = serializers.BooleanField(default=False)
