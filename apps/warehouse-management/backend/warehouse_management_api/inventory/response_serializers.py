"""Wire schemas for inventory projections, separate from ORM representations."""
from rest_framework import serializers


class InventoryAgingRowSerializer(serializers.Serializer):
    materialStatus = serializers.CharField()
    locationStatus = serializers.CharField()
    id = serializers.CharField()
    companyId = serializers.CharField()
    companyName = serializers.CharField()
    companyCode = serializers.CharField()
    materialId = serializers.CharField()
    lotId = serializers.CharField()
    warehouseId = serializers.CharField()
    locationId = serializers.CharField()
    onHandQuantity = serializers.CharField()
    lockedQuantity = serializers.CharField()
    safetyQuantity = serializers.CharField()
    status = serializers.CharField()
    lastMovementAt = serializers.CharField(allow_null=True)
    recentTrend = serializers.CharField()
    movementCount30D = serializers.IntegerField()
    rowVersion = serializers.CharField()
    createdAt = serializers.CharField()
    updatedAt = serializers.CharField()
    version = serializers.CharField()
    materialCode = serializers.CharField()
    materialName = serializers.CharField()
    specification = serializers.CharField()
    category = serializers.CharField()
    categoryId = serializers.CharField(allow_null=True)
    categoryCode = serializers.CharField(allow_blank=True)
    categoryPath = serializers.CharField(allow_blank=True)
    unit = serializers.CharField()
    warehouseName = serializers.CharField()
    locationCode = serializers.CharField()
    batchNo = serializers.CharField()
    availableQuantity = serializers.CharField()
    unitCost = serializers.CharField()
    inventoryValue = serializers.CharField()
    receivedDate = serializers.CharField()
    materialBarcode = serializers.CharField()
    batchBarcode = serializers.CharField()
    ageDays = serializers.IntegerField()
    movement30d = serializers.IntegerField()
    highFrequency = serializers.BooleanField()
    longIdle = serializers.BooleanField()
    abnormal = serializers.BooleanField()


class AgingThresholdSerializer(serializers.Serializer):
    fastDays = serializers.CharField()
    fastMoves = serializers.CharField()
    agedDays = serializers.CharField()
    agedMoves = serializers.CharField()
    highValue = serializers.CharField()


class AgingMetadataSerializer(serializers.Serializer):
    businessDate = serializers.CharField()
    thresholds = AgingThresholdSerializer()
    summary = serializers.DictField()


class UnitBalanceSerializer(serializers.Serializer):
    unit = serializers.CharField()
    onHandQuantity = serializers.CharField()
    lockedQuantity = serializers.CharField()
    availableQuantity = serializers.CharField()


class BalanceSummarySerializer(serializers.Serializer):
    companyIds = serializers.ListField(child=serializers.CharField(), required=False)
    byUnit = UnitBalanceSerializer(many=True)
    valueTotal = serializers.CharField()
    skuCount = serializers.IntegerField()
    count = serializers.IntegerField()
    alerts = serializers.IntegerField()


class BalanceMetadataSerializer(serializers.Serializer):
    summary = BalanceSummarySerializer()
    facets = serializers.DictField()
