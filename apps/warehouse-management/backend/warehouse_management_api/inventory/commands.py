from rest_framework import serializers
from ..platform_api.serializers import CommandSerializer, StrictSerializer, StringIdField, DecimalStringField, ListQuerySerializer


class LockInput(CommandSerializer):
    id = StringIdField(required=False)
    lockedQuantity = DecimalStringField(required=False)


class AdjustmentInput(CommandSerializer):
    balanceId = StringIdField(required=False)
    quantityDelta = DecimalStringField(signed=True, required=False)
    reason = serializers.CharField(required=False, allow_blank=True)
    date = serializers.CharField(required=False, allow_blank=True)


class InventoryQuerySerializer(StrictSerializer):
    def to_internal_value(self, data):
        if set(data) - set(self.fields):
            from ..application.errors import DomainError
            raise DomainError('库存查询包含未知条件', code='INVALID_FILTER')
        return super().to_internal_value(data)


class BalanceQuerySerializer(ListQuerySerializer, InventoryQuerySerializer):
    category = serializers.CharField(required=False, allow_blank=True)
    batch = serializers.CharField(required=False, allow_blank=True)
    productId = serializers.CharField(required=False, allow_blank=True)
    minAvailable = serializers.CharField(required=False, allow_blank=True)
    maxAvailable = serializers.CharField(required=False, allow_blank=True)
    lastMovementDays = serializers.CharField(required=False, allow_blank=True)


class AgingQuerySerializer(BalanceQuerySerializer):
    mode = serializers.CharField(required=False)


class LedgerQuerySerializer(InventoryQuerySerializer):
    categoryId = serializers.CharField(required=False, allow_blank=True)
    includeDescendants = serializers.BooleanField(required=False)
    uncategorized = serializers.BooleanField(required=False)
    companyId = serializers.CharField(required=False, allow_blank=True)
    page = serializers.CharField(required=False)
    pageSize = serializers.CharField(required=False)
    materialId = serializers.CharField(required=False, allow_blank=True)
    warehouseId = serializers.CharField(required=False, allow_blank=True)
    locationId = serializers.CharField(required=False, allow_blank=True)
    lotId = serializers.CharField(required=False, allow_blank=True)
    dateStart = serializers.CharField(required=False, allow_blank=True)
    dateEnd = serializers.CharField(required=False, allow_blank=True)
    fiscalYear = serializers.CharField(required=False, allow_blank=True)
    fiscalPeriod = serializers.CharField(required=False, allow_blank=True)
