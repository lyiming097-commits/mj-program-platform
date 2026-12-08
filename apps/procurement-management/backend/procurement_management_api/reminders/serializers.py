from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, CommandSerializer


class TargetInput(StrictSerializer):
    taskId = s.UUIDField(required=False)
    purchaseOrderId = s.UUIDField(required=False)

    def validate(self, data):
        if bool(data.get("taskId")) == bool(data.get("purchaseOrderId")):
            raise s.ValidationError("必须且只能关联一个采购任务或采购合同")
        return data


class CreateInput(TargetInput):
    ledgerId = s.UUIDField()
    operationId = s.UUIDField()
    nodeKey = s.CharField(max_length=64)
    recipientUserId = s.CharField(max_length=64)
    content = s.CharField(max_length=10000, required=False, allow_blank=True, default="")
    dueDate = s.DateField(required=False, allow_null=True, default=None)


class CompleteInput(CommandSerializer):
    ledgerId = s.UUIDField()
    operationId = s.UUIDField()
    note = s.CharField(max_length=10000, required=False, allow_blank=True, default="")


class ListInput(StrictSerializer):
    ledgerId = s.UUIDField(required=False)
    scope = s.ChoiceField(choices=["received", "sent", "mine", "all"], default="mine")
    status = s.ChoiceField(choices=["open", "done", "all"], default="open")
    node = s.CharField(max_length=80, required=False, default="all")
    person = s.CharField(max_length=64, required=False, allow_blank=True, default="")
    q = s.CharField(max_length=500, required=False, allow_blank=True, default="")
    taskId = s.UUIDField(required=False)
    purchaseOrderId = s.UUIDField(required=False)
    page = s.IntegerField(min_value=1, required=False)
    pageSize = s.IntegerField(min_value=1, max_value=100, required=False)
