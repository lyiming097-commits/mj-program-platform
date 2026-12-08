from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ref, stock_quantity


class ProductionSheetFreeze(LedgerRecord):
    kind = models.CharField(max_length=16)
    sheet_id = models.UUIDField()
    snapshot = models.JSONField()
    signature = models.CharField(max_length=64)
    runs = models.ManyToManyField('procurement_management_api.BomRun', related_name='frozen_task_sheets')

    class Meta(LedgerRecord.Meta):
        db_table = 'production_sheet_freezes'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(
            fields=['kind', 'sheet_id'], name='production_frozen_sheet_unique')]


class ProductionSheetDispatch(LedgerRecord):
    freeze = ref('ProductionSheetFreeze', related_name='dispatches')
    delivery = ref('ProductionBridgeDelivery')
    status = models.CharField(max_length=24, default='pending', db_index=True)
    received_at = models.DateTimeField(null=True)
    remote_sheet_id = models.UUIDField(null=True)
    withdrawal = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_sheet_dispatches'


class ProductionSheetClaim(LedgerRecord):
    dispatch = ref('ProductionSheetDispatch', related_name='claims')
    sheet_line_id = models.UUIDField()
    source_key = models.CharField(max_length=200)
    quantity = stock_quantity()
    active = models.BooleanField(default=True)
    batch = ref('ProductionReleaseBatch', null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_sheet_claims'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['source_key'], condition=Q(active=True),
                                    name='production_active_dispatch_source'),
            models.UniqueConstraint(fields=['dispatch', 'sheet_line_id'], name='production_dispatch_line_unique'),
            models.CheckConstraint(condition=Q(quantity__gt=0), name='production_dispatch_quantity_positive')]


class LegacyProductionGrant(LedgerRecord):
    task = models.OneToOneField('procurement_management_api.WorkshopTask', on_delete=models.PROTECT)
    manifest_signature = models.CharField(max_length=64)

    class Meta(LedgerRecord.Meta):
        db_table = 'legacy_production_grants'
