from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, CommandSerializer, ExactDecimal, Quantity
from .foundation import NAMES
from .feeding_inputs import FeedingSelection


class Command(CommandSerializer):
    operationId = s.UUIDField()


class RouteStepSelection(StrictSerializer):
    processCode = s.CharField(max_length=32)


class RouteSelection(StrictSerializer):
    lineId = s.UUIDField()
    steps = RouteStepSelection(many=True, allow_empty=False, max_length=64)


class Issue(Command):
    routeSignature = s.CharField(max_length=64)
    routes = RouteSelection(many=True, required=False)
    workshops = s.ListField(child=s.ChoiceField(choices=tuple(NAMES)), required=False)
    feedingPlan = FeedingSelection(many=True, required=False, default=list)


class FeedingCommand(Command):
    feedingPlan = FeedingSelection(many=True, required=False, default=list)


class Plan(Command):
    plannedStart = s.DateField(allow_null=True, required=False)
    plannedEnd = s.DateField(allow_null=True, required=False)


class Report(Command):
    operationIndex = s.IntegerField(min_value=0)
    quantity = Quantity(min_value='0.000001', required=False, allow_null=True)
    workerUserId = s.CharField(max_length=64)
    wageMode = s.ChoiceField(choices=["", "time", "piece"], default="")
    hours = ExactDecimal(min_value=0, default=0)
    rate = ExactDecimal(min_value=0, default=0)
    note = s.CharField(max_length=2000, allow_blank=True, default="")
    occurredAt = s.DateTimeField(required=False)


class Handoff(Command):
    decision = s.ChoiceField(choices=["accept", "rework"])
    recipientUserId = s.CharField(max_length=64)
    reworkFrom = s.IntegerField(min_value=0, default=0)
    note = s.CharField(max_length=2000, allow_blank=True, default="")
    occurredAt = s.DateTimeField(required=False)


class Reorder(Command):
    taskIds = s.ListField(child=s.UUIDField(), allow_empty=False, max_length=1000, required=False)
    orderIds = s.ListField(child=s.UUIDField(), allow_empty=False, max_length=1000, required=False)

    def validate(self, data):
        if ('taskIds' in data) == ('orderIds' in data):
            raise s.ValidationError('请选择订单排序或任务排序')
        return data


class ResourceInput(StrictSerializer):
    id = s.UUIDField(required=False)
    name = s.CharField(max_length=100)
    staff = s.IntegerField(min_value=0, max_value=10000)
    enabled = s.BooleanField(default=True)


class IssueDefaults(StrictSerializer):
    leaderUserId = s.CharField(max_length=64, allow_blank=True, default="")
    groupId = s.UUIDField(allow_null=True, default=None)


class Configuration(Command):
    staff = s.IntegerField(min_value=0, max_value=10000)
    dailyHours = ExactDecimal(min_value="0", max_value=24)
    continuationDays = ExactDecimal(min_value=0, max_value=365)
    shortProcessName = s.CharField(max_length=100, allow_blank=True)
    minPercent = ExactDecimal(min_value=100, default=100)
    maxPercent = ExactDecimal(min_value="100.0001", default=105)
    resources = ResourceInput(many=True, allow_empty=True, default=list)
    issueDefaults = IssueDefaults(required=False)


class Receipt(Command):
    receiptId = s.UUIDField()
