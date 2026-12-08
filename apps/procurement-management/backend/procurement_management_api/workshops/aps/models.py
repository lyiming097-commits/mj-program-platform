"""Additive APS records. Ledger workshop configurations remain independent."""
from django.db import models
from django.db.models import Q
from ...shared.models import Record, ref, stock_quantity


class APSResource(Record):
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=100)
    confirmed = models.BooleanField(default=False)
    staff = models.PositiveIntegerField(default=0)
    daily_hours = stock_quantity(0)
    weekdays = models.JSONField(default=list)

    class Meta(Record.Meta):
        db_table = 'aps_resources'
        constraints = [models.CheckConstraint(condition=Q(daily_hours__gte=0, daily_hours__lte=24), name='aps_resource_hours')]


class APSCalendarDay(Record):
    resource = ref('APSResource', related_name='days')
    date = models.DateField()
    staff = models.PositiveIntegerField()
    daily_hours = stock_quantity()
    reason = models.CharField(max_length=2000)

    class Meta(Record.Meta):
        db_table = 'aps_calendar_days'
        constraints = [models.UniqueConstraint(fields=['resource', 'date'], name='aps_calendar_date'),
                       models.CheckConstraint(condition=Q(daily_hours__gte=0, daily_hours__lte=24), name='aps_day_hours')]


class APSTransfer(Record):
    source = ref('APSResource', related_name='outgoing')
    target = ref('APSResource', related_name='incoming')
    start = models.DateField()
    end = models.DateField()
    staff = models.PositiveIntegerField()
    daily_hours = stock_quantity()
    reason = models.CharField(max_length=2000)
    cancelled = models.BooleanField(default=False)

    class Meta(Record.Meta):
        db_table = 'aps_transfers'
        constraints = [models.CheckConstraint(condition=Q(end__gte=models.F('start'), staff__gt=0, daily_hours__gt=0, daily_hours__lte=24) & ~Q(source=models.F('target')), name='aps_transfer_valid')]


class APSPlan(Record):
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=16, default='draft')
    base_token = models.CharField(max_length=64)
    start = models.DateField()
    end = models.DateField()
    ledger_ids = models.JSONField(default=list)
    published_at = models.DateTimeField(null=True)
    override_reason = models.CharField(max_length=2000, blank=True)
    validation = models.JSONField(default=dict)
    history = models.JSONField(default=list)

    class Meta(Record.Meta):
        db_table = 'aps_plans'
        constraints = [models.CheckConstraint(condition=Q(end__gte=models.F('start')), name='aps_plan_dates')]


class APSPlanItem(Record):
    plan = ref('APSPlan', related_name='items')
    task = ref('WorkshopTask')
    start = models.DateField(null=True)
    end = models.DateField(null=True)
    priority = models.PositiveSmallIntegerField(default=0)
    locked = models.BooleanField(default=False)
    daily_load = models.JSONField(default=dict)
    before = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = 'aps_plan_items'
        constraints = [models.UniqueConstraint(fields=['plan', 'task'], name='aps_plan_task')]


class APSTaskPolicy(Record):
    task = models.OneToOneField('procurement_management_api.WorkshopTask', on_delete=models.PROTECT, related_name='aps_policy')
    priority = models.PositiveSmallIntegerField(default=0)
    locked = models.BooleanField(default=False)

    class Meta(Record.Meta):
        db_table = 'aps_task_policies'


class APSDailyLoad(Record):
    task = ref('WorkshopTask', related_name='aps_loads')
    date = models.DateField()
    hours = stock_quantity()
    source_signature = models.CharField(max_length=64)

    class Meta(Record.Meta):
        db_table = 'aps_daily_loads'
        constraints = [models.UniqueConstraint(fields=['task', 'date'], name='aps_load_date'),
                       models.CheckConstraint(condition=Q(hours__gte=0), name='aps_load_positive')]


class APSException(Record):
    task = ref('WorkshopTask', null=True)
    resource = ref('APSResource', null=True)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=32)
    owner_user_id = models.CharField(max_length=64)
    owner_name = models.CharField(max_length=255)
    status = models.CharField(max_length=16, default='open')
    notes = models.JSONField(default=list)

    class Meta(Record.Meta):
        db_table = 'aps_exceptions'


class APSMutex(models.Model):
    key = models.CharField(max_length=32, primary_key=True)

    class Meta:
        app_label = 'procurement_management_api'
        db_table = 'aps_mutex'


class APSCommand(Record):
    operation_id = models.UUIDField(unique=True)
    signature = models.CharField(max_length=64)
    result = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = 'aps_commands'
