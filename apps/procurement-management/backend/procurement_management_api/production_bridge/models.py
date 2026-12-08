"""Durable at-least-once delivery with idempotent receivers."""
import uuid
from django.db import models
from ..shared.models import Record

class ProductionBridgeInbox(models.Model):
    operation_id = models.UUIDField(primary_key=True)
    signature = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table = 'production_bridge_inbox'

class ProductionBridgeDelivery(Record):
    action = models.CharField(max_length=64)
    payload = models.JSONField()
    status = models.CharField(max_length=16, default='pending', db_index=True)
    result = models.JSONField(default=dict)
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)
    class Meta(Record.Meta):
        db_table = 'production_bridge_deliveries'

from ..shared.models import LedgerRecord, ref, stock_quantity
from django.db.models import Q

class ProductionReleaseIntent(LedgerRecord):
    product = ref('TaskProduct', related_name='production_release_intents')
    split_key = models.CharField(max_length=128, blank=True)
    run = ref('BomRun')
    config = models.JSONField()
    route_context = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='pending')
    error = models.TextField(blank=True)
    class Meta(LedgerRecord.Meta):
        db_table = 'production_release_intents'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['product','split_key'],name='production_release_target')]

class ProductionReleaseBatch(LedgerRecord):
    intent = ref('ProductionReleaseIntent', related_name='batches')
    source_line = ref('ProductionLine', null=True, related_name='release_batches')
    assembly_target = ref('AssemblyTarget', null=True, related_name='release_batches')
    quantity = stock_quantity()
    payload = models.JSONField()
    status = models.CharField(max_length=24, default='pending')
    delivery = ref('ProductionBridgeDelivery', null=True)
    progress_revision = models.PositiveBigIntegerField(default=0)
    progress_snapshot = models.JSONField(default=dict)
    class Meta(LedgerRecord.Meta):
        db_table = 'production_release_batches'
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=Q(quantity__gt=0),name='production_release_positive')]

class ProductionExternalExecution(LedgerRecord):
    batch = ref('ProductionReleaseBatch', related_name='executions')
    task = models.OneToOneField('procurement_management_api.WorkshopTask', on_delete=models.PROTECT,related_name='external_execution')
    progress_revision = models.PositiveBigIntegerField(default=0)
    class Meta(LedgerRecord.Meta):
        db_table = 'production_external_executions'
