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

from ..shared.models import ref

class ProductionSourceBinding(Record):
    external_id = models.CharField(max_length=200, unique=True)
    revision = models.PositiveBigIntegerField()
    signature = models.CharField(max_length=64)
    product = ref('SourceProduct')
    payload = models.JSONField()
    class Meta(Record.Meta):
        db_table = 'production_source_bindings'

class ProductionIncomingBatch(Record):
    binding = ref('ProductionSourceBinding', related_name='batches')
    payload = models.JSONField()
    status = models.CharField(max_length=16, default='active')
    cancellation = models.JSONField(default=dict)
    material_revision = models.PositiveBigIntegerField(default=0)
    material_facts = models.JSONField(default=dict)
    class Meta(Record.Meta):
        db_table = 'production_incoming_batches'

class ProductionSourceRevision(Record):
    binding = ref('ProductionSourceBinding',related_name='revisions')
    revision = models.PositiveBigIntegerField()
    signature = models.CharField(max_length=64)
    payload = models.JSONField()
    route_conditions = models.JSONField(default=dict)
    class Meta(Record.Meta):
        db_table = 'production_source_revisions'
        constraints = [models.UniqueConstraint(fields=['binding','revision'],name='production_source_revision_unique')]

class ProductionIntegratedExecution(Record):
    batch = ref('ProductionIncomingBatch', related_name='executions')
    task = models.OneToOneField('production_scheduling_api.WorkshopTask',on_delete=models.PROTECT,related_name='integration')
    progress_revision = models.PositiveBigIntegerField(default=0)
    class Meta(Record.Meta):
        db_table = 'production_integrated_executions'

class ProductionIssueDefaults(Record):
    workshop = models.OneToOneField('production_scheduling_api.Workshop',on_delete=models.PROTECT,related_name='issue_defaults')
    leader_user_id = models.CharField(max_length=64)
    leader_name = models.CharField(max_length=255)
    group = ref('WorkshopResource',null=True)
    class Meta(Record.Meta):
        db_table = 'production_issue_defaults'

class ProductionMaterialFeedingRule(Record):
    route = ref('MaterialProcessRoute',related_name='feeding_rules')
    material_code = models.CharField(max_length=128)
    material_unit = models.CharField(max_length=32)
    route_position = models.PositiveIntegerField()
    class Meta(Record.Meta):
        db_table = 'production_material_feeding_rules'
        constraints = [models.UniqueConstraint(fields=['route','material_code','material_unit'],name='production_feeding_rule_unique')]
