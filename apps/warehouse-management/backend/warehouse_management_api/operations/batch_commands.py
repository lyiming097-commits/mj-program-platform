"""Strict batch wire contracts; legacy purchase endpoints remain compatible."""
from rest_framework import serializers
from ..platform_api.serializers import CommandSerializer, StringIdField
from .commands import InboundCreateInput, InboundLineInput, ArrivalInput, PutawayInput, ReceiptInput


class BatchCommand(CommandSerializer):
    companyId = StringIdField(required=True, allow_null=False)
    key = serializers.UUIDField(required=True, format='hex_verbose')
    inboundType = serializers.CharField(required=False)


class BatchSourceItem(ReceiptInput):
    orderId = StringIdField(required=True, allow_null=False)
    key = serializers.UUIDField(required=True, format='hex_verbose')
    revision = serializers.CharField(required=True)


class BatchSourceInput(BatchCommand):
    orders = BatchSourceItem(many=True, allow_empty=False)


class BatchCreateLine(InboundLineInput):
    warehouseId = StringIdField(required=False)


class BatchCreateItem(InboundCreateInput):
    key = serializers.UUIDField(required=True, format='hex_verbose')
    lines = BatchCreateLine(many=True, allow_empty=False)


class BatchCreateInput(BatchCommand):
    inboundType = serializers.ChoiceField(choices=('退料入库', '其他入库'))
    documents = BatchCreateItem(many=True, allow_empty=False)


class BatchArrivalItem(ArrivalInput):
    id = StringIdField(required=True, allow_null=False)
    version = serializers.CharField(required=True)
    key = serializers.UUIDField(required=True, format='hex_verbose')


class BatchPutawayItem(PutawayInput):
    id = StringIdField(required=True, allow_null=False)
    version = serializers.CharField(required=True)
    key = serializers.UUIDField(required=True, format='hex_verbose')


class BatchPostItem(CommandSerializer):
    id = StringIdField(required=True, allow_null=False)
    version = serializers.CharField(required=True)
    key = serializers.UUIDField(required=True, format='hex_verbose')


class BatchArrivalInput(BatchCommand):
    receipts = BatchArrivalItem(many=True, allow_empty=False)


class BatchPutawayInput(BatchCommand):
    receipts = BatchPutawayItem(many=True, allow_empty=False)


class BatchPostInput(BatchCommand):
    receipts = BatchPostItem(many=True, allow_empty=False)
