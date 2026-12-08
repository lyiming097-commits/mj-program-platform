"""Durable publication and idempotent receipts for the warehouse service."""
from django.db import models
from ..shared.models import LedgerRecord, Record, ref


class WarehousePublication(LedgerRecord):
    order = models.OneToOneField('procurement_management_api.PurchaseOrder', on_delete=models.PROTECT, related_name='warehouse_publication')
    line_ids = models.JSONField(default=list)
    publication_version = models.PositiveBigIntegerField(default=1)
    published_by_name = models.CharField(max_length=128, blank=True)
    buyer_name = models.CharField(max_length=128, blank=True)
    approver_name = models.CharField(max_length=128, blank=True)
    sync_status = models.CharField(max_length=16, default='pending')
    sync_error = models.TextField(blank=True)
    synced_at = models.DateTimeField(null=True)
    warehouse_company_id = models.CharField(max_length=64, blank=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_publications'


class WarehouseDispatchCommand(Record):
    command_key = models.UUIDField(unique=True)
    content_signature = models.CharField(max_length=64)
    result = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = 'warehouse_dispatch_commands'


class WarehouseMessage(Record):
    kind = models.CharField(max_length=16)
    source_key = models.CharField(max_length=160)
    source_revision = models.PositiveBigIntegerField()
    content_signature = models.CharField(max_length=64)
    payload = models.JSONField()

    class Meta(Record.Meta):
        db_table = 'warehouse_messages'
        constraints = [models.UniqueConstraint(fields=['kind', 'source_key', 'source_revision'], name='warehouse_message_version')]
