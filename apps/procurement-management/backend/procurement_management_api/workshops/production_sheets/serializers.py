from rest_framework import serializers as s
from ...shared.serializers import StrictSerializer
from ..serializers import Command


class ProductionLineIds(s.ListField):
    def __init__(self, **kwargs):
        super().__init__(child=s.UUIDField(), min_length=1, max_length=1000, **kwargs)

    def get_value(self, dictionary):
        return dictionary.get(self.field_name, s.empty)

    def to_internal_value(self, data):
        if isinstance(data, str):
            data = data.split(',')
        return super().to_internal_value(data)


class CandidatesQuery(StrictSerializer):
    ledgerId = s.UUIDField(required=False)
    taskId = s.UUIDField()
    workshop = s.ChoiceField(choices=['sheet', 'wood'])
    productionLineIds = ProductionLineIds(required=False)
    selectionOnly = s.BooleanField(default=False)

    def validate(self, data):
        if data['selectionOnly'] and not data.get('productionLineIds'):
            raise s.ValidationError({'productionLineIds': '批量办理必须提供明确的生产明细范围。'})
        return data


class ListQuery(s.Serializer):
    ledgerId = s.UUIDField(required=False)
    taskId = s.UUIDField(required=False)
    workshop = s.ChoiceField(choices=['sheet', 'wood'], required=False)
    productionLineIds = ProductionLineIds(required=False)


class Line(StrictSerializer):
    productionLineId = s.UUIDField()
    levelPath = s.CharField(max_length=255, allow_blank=True, default='')
    arrivalDate = s.DateField(allow_null=True, default=None)
    dueDate = s.DateField()
    remark = s.CharField(max_length=2000, allow_blank=True, default='')


class Save(Command):
    selectionOnly = s.BooleanField(required=False)
    ledgerId = s.UUIDField()
    taskId = s.UUIDField()
    workshop = s.ChoiceField(choices=['sheet', 'wood'])
    documentDate = s.DateField()
    contractName = s.CharField(max_length=255)
    orderNumber = s.CharField(max_length=100)
    leaderUserId = s.CharField(max_length=64)
    compilerUserId = s.CharField(max_length=64)
    taskType = s.ChoiceField(choices=['standard', 'custom', 'sample'])
    purposes = s.ListField(child=s.ChoiceField(choices=['发货生产', '常规备库', '销售预订单']), min_length=1, max_length=3)
    notes = s.CharField(max_length=10000, allow_blank=True, default='')
    lines = Line(many=True, allow_empty=False, max_length=1000)
