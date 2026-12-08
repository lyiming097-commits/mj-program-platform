from rest_framework import serializers
from ..shared.serializers import StrictSerializer, CommandSerializer, Quantity
from .models import ACTIONS


class CalculateInput(CommandSerializer):
    projection = serializers.ChoiceField(choices=["full", "workbench"], default="full")
    taskProductId = serializers.UUIDField()
    splitKey = serializers.CharField(max_length=128, allow_blank=True, default="")
    liveInventory = serializers.BooleanField(default=False)
    planningQuantity = Quantity(min_value='0.000001', required=False)
    planningScope = serializers.ChoiceField(choices=['parts', 'production'], default='parts')


class StockAllocationInput(StrictSerializer):
    snapshotId = serializers.UUIDField()
    quantity = Quantity(min_value='0.000001')


class DispositionInput(StrictSerializer):
    runLineId = serializers.UUIDField()
    action = serializers.ChoiceField(choices=ACTIONS)
    quantity = Quantity(min_value=0)
    extraStockQuantity = Quantity(min_value=0, default="0")
    sourceSnapshotId = serializers.UUIDField(required=False, allow_null=True)
    sourceLedgerId = serializers.UUIDField(required=False, allow_null=True)
    toWarehouseId = serializers.CharField(max_length=64, required=False, allow_blank=True)
    toLocationId = serializers.CharField(max_length=64, required=False, allow_blank=True)
    stockAllocations = StockAllocationInput(many=True, required=False, max_length=1000)
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")

    def validate(self, attrs):
        allocations = attrs.get('stockAllocations')
        if allocations is not None:
            if attrs['action'] != 'reserve' or not allocations or attrs.get('sourceSnapshotId'):
                raise serializers.ValidationError('多仓分配仅用于库存占用，且不能同时指定单仓来源')
            if len({row['snapshotId'] for row in allocations}) != len(allocations):
                raise serializers.ValidationError('同一库存来源不能重复分配')
        if attrs['action'] == 'transfer' and (not attrs.get('sourceLedgerId') or not attrs.get('sourceSnapshotId')):
            raise serializers.ValidationError('调拨须明确来源账套与全公司库存来源')
        return attrs


class ConfirmInput(CommandSerializer):
    operationId = serializers.UUIDField(required=False)
    items = DispositionInput(many=True, min_length=1, max_length=1000)
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")
