"""Explicit command schemas; business validation stays in the application layer."""
from rest_framework import serializers
from ..platform_api.serializers import StrictSerializer, CommandSerializer, StringIdField, DecimalStringField, InventoryCostField
from .description_inputs import HeaderDescriptionInput, LineDescriptionInput


class InboundLineInput(LineDescriptionInput):
    originalIssueLineId = StringIdField(required=False)
    materialId = StringIdField(required=False)
    registeredQuantity = DecimalStringField(required=False)
    quantity = DecimalStringField(required=False)
    unit = serializers.CharField(required=False)
    batchNo = serializers.CharField(required=False, allow_blank=True)
    unitCost = InventoryCostField(required=False)
    locationId = StringIdField(required=False)


class DocumentInput(CommandSerializer):
    date = serializers.CharField(required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    ownerUserId = serializers.CharField(required=False, allow_blank=True)
    ownerName = serializers.CharField(required=False, allow_blank=True)


class InboundCreateInput(DocumentInput, HeaderDescriptionInput):
    warehouseId = StringIdField(required=False)
    inboundType = serializers.CharField(required=False)
    sourceDisplay = serializers.CharField(required=False, allow_blank=True)
    sourceDocumentId = serializers.CharField(required=False, allow_blank=True)
    partyName = serializers.CharField(required=False, allow_blank=True)
    lines = InboundLineInput(many=True, required=False)
    # The shared manual movement form submits both movement kinds.
    outboundType = serializers.CharField(required=False)
    targetName = serializers.CharField(required=False, allow_blank=True)


class OutboundLineInput(LineDescriptionInput):
    balanceId = StringIdField(required=False)
    quantity = DecimalStringField(required=False)
    unit = serializers.CharField(required=False)
    lineId = StringIdField(required=False)


class OutboundCreateInput(DocumentInput, HeaderDescriptionInput):
    warehouseId = StringIdField(required=False)
    outboundType = serializers.CharField(required=False)
    sourceDisplay = serializers.CharField(required=False, allow_blank=True)
    sourceDocumentId = serializers.CharField(required=False, allow_blank=True)
    targetName = serializers.CharField(required=False, allow_blank=True)
    receiverName = serializers.CharField(required=False, allow_blank=True)
    lines = OutboundLineInput(many=True, required=False)
    inboundType = serializers.CharField(required=False)
    partyName = serializers.CharField(required=False, allow_blank=True)


class SalesShipInput(OutboundCreateInput):
    pushId = StringIdField(required=False)
    approvalId = StringIdField(required=False)
    requestId = StringIdField(required=False)


class ShipmentPrepareLine(StrictSerializer):
    id=StringIdField()
    balanceId=StringIdField()


class ShipmentPrepareInput(CommandSerializer):
    lines=ShipmentPrepareLine(many=True)


class ConsumptionLineInput(StrictSerializer):
    feedingLineId=StringIdField()
    balanceId=StringIdField()
    quantity=DecimalStringField()


class ConsumptionInput(DocumentInput):
    lines=ConsumptionLineInput(many=True)


class ReceiptLineInput(StrictSerializer):
    unitCost = InventoryCostField(required=False)
    lineId = StringIdField(required=False)
    quantity = DecimalStringField(required=False)
    warehouseId = StringIdField(required=False)
    locationId = StringIdField(required=False)
    batchNo = serializers.CharField(required=False, allow_blank=True)


class ReceiptInput(DocumentInput):
    orderId = StringIdField(required=False)
    taskId = StringIdField(required=False)
    warehouseId = StringIdField(required=False)
    locationId = StringIdField(required=False)
    lines = ReceiptLineInput(many=True, required=False)


class ArrivalLineInput(StrictSerializer):
    id = StringIdField(required=False)
    actualQuantity = DecimalStringField(required=False)
    batchNo = serializers.CharField(required=False, allow_blank=True)
    locationId = StringIdField(required=False)


class ArrivalInput(DocumentInput):
    warehouseId = StringIdField(required=False)
    assigneeName = serializers.CharField(required=False, allow_blank=True)
    lines = ArrivalLineInput(many=True, required=False)


class PutawayLineInput(StrictSerializer):
    id = StringIdField(required=False)
    locationId = StringIdField(required=False)


class PutawayInput(CommandSerializer):
    assigneeName = serializers.CharField(required=False, allow_blank=True)
    assigneeUserId = serializers.CharField(required=False, allow_blank=True)
    lines = PutawayLineInput(many=True, required=False)


class QualityLineInput(StrictSerializer):
    id = StringIdField()
    actualQuantity = DecimalStringField()
    acceptedQuantity = DecimalStringField()
    rejectedQuantity = DecimalStringField()
    note = serializers.CharField(required=False, allow_blank=True)


class QualityInput(CommandSerializer):
    id = StringIdField(required=False)
    note = serializers.CharField(required=False, allow_blank=True)
    lines = QualityLineInput(many=True)


class BatchQualityInput(CommandSerializer):
    receipts = QualityInput(many=True)


class BatchReceiptItem(ReceiptInput):
    orderId = StringIdField()


class BatchReceiptInput(CommandSerializer):
    orders = BatchReceiptItem(many=True)


class RequisitionLineInput(StrictSerializer):
    id = StringIdField(required=False)
    feedingLineId = StringIdField(required=False)
    balanceId = StringIdField(required=False)
    quantity = DecimalStringField(required=False)
    requestedQuantity = DecimalStringField(required=False)
    preparedQuantity = DecimalStringField(required=False)
    actualQuantity = DecimalStringField(required=False)
    unissuedReason = serializers.CharField(required=False, allow_blank=True)


class RequisitionInput(DocumentInput, HeaderDescriptionInput):
    id = StringIdField(required=False)
    taskId = StringIdField(required=False)
    warehouseId = StringIdField(required=False)
    receiverName = serializers.CharField(required=False, allow_blank=True)
    lines = RequisitionLineInput(many=True, required=False)


class TransferLineInput(LineDescriptionInput):
    sourceBalanceId = StringIdField(required=False)
    balanceId = StringIdField(required=False)
    toLocationId = StringIdField(required=False)
    toMaterialId = StringIdField(required=False)
    quantity = DecimalStringField(required=False)


class TransferInput(DocumentInput, HeaderDescriptionInput):
    toCompanyId = StringIdField(required=False)
    fromWarehouseId = StringIdField(required=False)
    toWarehouseId = StringIdField(required=False)
    transferType = serializers.CharField(required=False)
    lines = TransferLineInput(many=True, required=False)


class CountInput(DocumentInput):
    warehouseId = StringIdField(required=False)
    locationId = StringIdField(required=False)
    balanceIds = serializers.ListField(child=StringIdField(), required=False)
    scopeDescription = serializers.CharField(required=False, allow_blank=True)


class CountLineInput(StrictSerializer):
    id = StringIdField(required=False)
    countedQuantity = DecimalStringField(required=False)


class CountRecordInput(CommandSerializer):
    lines = CountLineInput(many=True, required=False)
