from decimal import Decimal
from rest_framework import serializers as s
from ..configuration import NAMES


class Query(s.Serializer):
    masterTaskId = s.UUIDField(required=False, allow_null=True)
    ledgerIds = s.ListField(child=s.UUIDField(), required=False, default=list)
    workshop = s.ChoiceField(choices=('', *NAMES), default='')
    q = s.CharField(max_length=200, allow_blank=True, default='')
    state = s.ChoiceField(choices=['', 'unscheduled', 'scheduled', 'running', 'done'], default='')
    scheduleState = s.ChoiceField(choices=['', 'none', 'partial', 'full'], default='')
    executionState = s.ChoiceField(choices=['', 'pending', 'running', 'done'], default='')
    priority = s.ChoiceField(choices=['', '0', '1', '2'], default='')
    locked = s.ChoiceField(choices=['', 'true', 'false'], default='')
    dueStart = s.DateField(required=False)
    dueEnd = s.DateField(required=False)
    risk = s.ChoiceField(choices=['', 'any', 'overdue', 'delivery', 'hours', 'material', 'shortage'], default='')
    metric = s.ChoiceField(choices=['', 'unscheduled', 'running', 'risk'], default='')
    sort = s.ChoiceField(choices=['sequence', 'due', '-due', 'priority', 'hours', '-hours', 'calendar'], default='sequence')
    group = s.ChoiceField(choices=['', 'order'], default='')
    focusTaskId = s.UUIDField(required=False, allow_null=True)
    page = s.IntegerField(min_value=1, default=1)
    riskPage = s.IntegerField(min_value=1, default=1)
    pageSize = s.ChoiceField(choices=[20, 50, 100], default=20)
    start = s.DateField(required=False)
    end = s.DateField(required=False)
    planId = s.UUIDField(required=False, allow_null=True)
    includePool = s.BooleanField(default=True)
    poolSort = s.ChoiceField(choices=['priority_due', 'due'], default='priority_due')

    def validate(self, data):
        if data.get('dueStart') and data.get('dueEnd') and data['dueStart'] > data['dueEnd']:
            raise s.ValidationError('交期结束不得早于开始')
        return data


class CalendarQuery(Query):
    workshop = s.ChoiceField(choices=tuple(NAMES), required=True)


class Command(s.Serializer):
    operationId = s.UUIDField()
    expectedVersion = s.CharField(required=False)


class SheetQuery(Query):
    risk = s.ChoiceField(choices=['', 'any', 'overdue', 'delivery', 'hours', 'material', 'shortage', 'execution'], default='')
    locked = s.ChoiceField(choices=['', 'true', 'partial', 'false'], default='')


class SheetDetailQuery(s.Serializer):
    planId = s.UUIDField(required=False, allow_null=True)


class Resource(Command):
    expectedVersion = s.CharField()
    staff = s.IntegerField(min_value=0, max_value=100000)
    dailyHours = s.DecimalField(max_digits=12, decimal_places=6, min_value=0, max_value=24)
    weekdays = s.ListField(child=s.IntegerField(min_value=0, max_value=6), allow_empty=True)
    confirmed = s.BooleanField()


class Day(Command):
    expectedVersion = s.CharField()
    resourceId = s.UUIDField()
    date = s.DateField()
    staff = s.IntegerField(min_value=0, max_value=100000)
    dailyHours = s.DecimalField(max_digits=12, decimal_places=6, min_value=0, max_value=24)
    reason = s.CharField(max_length=2000)
    remove = s.BooleanField(default=False)


class Transfer(Command):
    sourceId = s.UUIDField()
    targetId = s.UUIDField()
    start = s.DateField()
    end = s.DateField()
    staff = s.IntegerField(min_value=1, max_value=100000)
    dailyHours = s.DecimalField(max_digits=12, decimal_places=6, min_value=Decimal('0.000001'), max_value=24)
    reason = s.CharField(max_length=2000)
    cancelled = s.BooleanField(default=False)


class TransferPreview(Transfer):
    operationId = s.UUIDField(required=False)
    transferId = s.UUIDField(required=False, allow_null=True)


class Item(s.Serializer):
    taskId = s.UUIDField()
    start = s.DateField(allow_null=True)
    end = s.DateField(allow_null=True)
    priority = s.IntegerField(min_value=0, max_value=2, default=0)
    locked = s.BooleanField(default=False)


class Plan(Command):
    name = s.CharField(max_length=200)
    start = s.DateField()
    end = s.DateField()
    ledgerIds = s.ListField(child=s.UUIDField(), default=list)
    items = Item(many=True, default=list)


class Action(Command):
    expectedVersion = s.CharField()
    reason = s.CharField(max_length=2000, allow_blank=True, default='')
    taskIds = s.ListField(child=s.UUIDField(), default=list)
    replace = s.BooleanField(default=False)


class ExceptionInput(Command):
    title = s.CharField(max_length=200)
    kind = s.ChoiceField(choices=['capacity', 'material', 'delivery', 'quality', 'production', 'staff'])
    ownerUserId = s.CharField(max_length=64)
    taskId = s.UUIDField(allow_null=True, default=None)
    resourceId = s.UUIDField(allow_null=True, default=None)
    note = s.CharField(max_length=2000)
    status = s.ChoiceField(choices=['open', 'processing', 'closed'], default='open')
