from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity
from ..workshops.serializers import Command, FeedingCommand


class Dispatch(FeedingCommand):
    routeSignature = s.CharField(max_length=64)


class Line(StrictSerializer):
    levelPath = s.CharField(max_length=255, allow_blank=True, required=False, default='')
    arrivalDate = s.DateField(allow_null=True, required=False, default=None)
    productionNumber = s.CharField(max_length=100, allow_blank=True, default='')
    remark = s.CharField(max_length=2000, allow_blank=True, default='')
    taskProductId = s.UUIDField()
    splitKey = s.CharField(max_length=128, allow_blank=True, default="")
    quantity = Quantity(min_value="0.000001")
    dueDate = s.DateField()


class Save(Command):
    notes = s.CharField(max_length=10000, allow_blank=True, default='')
    taskId = s.UUIDField()
    documentDate = s.DateField()
    taskType = s.ChoiceField(choices=["standard", "custom", "sample"])
    purposes = s.ListField(child=s.CharField(max_length=100), min_length=1, max_length=20)
    contractName = s.CharField(max_length=255)
    orderNumber = s.CharField(max_length=100)
    groupId = s.UUIDField()
    leaderUserId = s.CharField(max_length=64)
    compilerUserId = s.CharField(max_length=64)
    lines = Line(many=True, allow_empty=False)
