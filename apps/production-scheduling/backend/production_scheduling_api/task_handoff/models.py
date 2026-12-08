from django.db import models
from django.db.models import Q
from ..shared.models import Record, ref


class ReceivedProductionSheet(Record):
    source_app = models.CharField(max_length=64)
    source_ledger_id = models.UUIDField()
    source_sheet_id = models.UUIDField()
    kind = models.CharField(max_length=16)
    source_signature = models.CharField(max_length=64)
    source_version = models.PositiveBigIntegerField()
    header = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta(Record.Meta):
        db_table = 'received_production_sheets'
        constraints = [models.UniqueConstraint(fields=['source_app','source_ledger_id','source_sheet_id','kind'],
                                               name='received_production_sheet_unique')]


class ReceivedProductionDispatch(Record):
    sheet = ref('ReceivedProductionSheet', related_name='dispatches')
    signature = models.CharField(max_length=64)
    status = models.CharField(max_length=24, default='received')
    withdrawal = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = 'received_production_dispatches'


class ReceivedProductionLine(Record):
    sheet = ref('ReceivedProductionSheet', related_name='lines')
    dispatch = ref('ReceivedProductionDispatch', related_name='lines')
    source_line_id = models.UUIDField()
    source_key = models.CharField(max_length=200)
    line_no = models.PositiveIntegerField()
    payload = models.JSONField()
    active = models.BooleanField(default=True)
    batch = ref('ProductionIncomingBatch', null=True, related_name='received_lines')
    registration = ref('ProductionBridgeDelivery', null=True)

    class Meta(Record.Meta):
        db_table = 'received_production_lines'
        constraints = [models.UniqueConstraint(fields=['source_key'], condition=Q(active=True),
                                               name='received_production_active_source'),
            models.UniqueConstraint(fields=['sheet','source_line_id'],condition=Q(active=True),name='received_active_sheet_line')]
