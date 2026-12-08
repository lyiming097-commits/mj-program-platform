from rest_framework import serializers
from ...platform_api.serializers import CommandSerializer, StrictSerializer, StringIdField
from ...application.batch_outbound.catalog import STAGES, check_stage
from ..commands import OutboundCreateInput, TransferInput, RequisitionInput, ShipmentPrepareInput


class ItemIdentity(CommandSerializer):
    id = StringIdField(required=False)
    clientKey = serializers.CharField(required=False, max_length=128)


class OutboundItem(OutboundCreateInput, ItemIdentity):
    pass


class TransferItem(TransferInput, ItemIdentity):
    pass


class RequisitionItem(RequisitionInput, ItemIdentity):
    pass


class PreparationItem(ShipmentPrepareInput, ItemIdentity):
    pass


class BatchInput(CommandSerializer):
    companyId = StringIdField()
    key = serializers.CharField()
    type = serializers.ChoiceField(choices=tuple(STAGES))
    items = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=200)


def validate_input(data, stage):
    schema = BatchInput(data=data)
    schema.is_valid(raise_exception=True)
    payload = schema.validated_data
    kind = payload['type']
    check_stage(kind, stage)
    item_schema = (RequisitionItem if kind == 'production' and stage in ('create', 'save', 'post') else
                   PreparationItem if kind == 'sales' and stage == 'prepare' else
                   TransferItem if kind == 'transfer' and stage == 'create' else
                   OutboundItem if kind == 'other' and stage == 'create' else ItemIdentity)
    items = item_schema(data=payload['items'], many=True)
    items.is_valid(raise_exception=True)
    return {**payload, 'items': items.validated_data}


class CandidateQuery(StrictSerializer):
    ids = serializers.CharField(required=False, allow_blank=True)
    sourceIds = serializers.CharField(required=False, allow_blank=True)
    type = serializers.ChoiceField(choices=tuple(STAGES))
    stage = serializers.CharField()
    q = serializers.CharField(required=False, allow_blank=True)
    status = serializers.CharField(required=False, allow_blank=True)
    warehouseId = StringIdField(required=False, allow_blank=True)
    dateStart = serializers.DateField(required=False)
    dateEnd = serializers.DateField(required=False)
    page = serializers.IntegerField(required=False, min_value=1)
    pageSize = serializers.IntegerField(required=False, min_value=1, max_value=200)

    def validate(self, data):
        check_stage(data['type'], data['stage'])
        if data.get('dateStart') and data.get('dateEnd') and data['dateStart'] > data['dateEnd']:
            raise serializers.ValidationError('开始日期不能晚于结束日期')
        return data
