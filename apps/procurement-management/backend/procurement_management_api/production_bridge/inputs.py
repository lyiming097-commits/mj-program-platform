from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity

class Actor(StrictSerializer):
    userId=s.CharField(max_length=64)
    actorUserId=s.CharField(max_length=64,required=False)

class WarehouseCommand(StrictSerializer):
    operationId=s.UUIDField()
    batchId=s.UUIDField()
    taskId=s.UUIDField()
    actor=Actor()

class Progress(StrictSerializer):
    operationId=s.UUIDField()
    batchId=s.UUIDField()
    taskId=s.UUIDField()
    revision=s.IntegerField(min_value=1)
    quantity=Quantity(min_value='0.000001')
    completedQuantity=Quantity(min_value=0)
    handedQuantity=Quantity(min_value=0)
    operationTotals=s.ListField(child=Quantity(min_value=0),min_length=1,max_length=64)
    cycle=s.IntegerField(min_value=1)
    status=s.ChoiceField(choices=['pending','scheduled','running','done','handed_off','cancelled'])
    plan=s.JSONField(default=dict)
    actor=Actor()

