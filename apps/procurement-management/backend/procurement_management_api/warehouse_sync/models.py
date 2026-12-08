from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord

ACTIVE = ('queued', 'running', 'retry_wait')


class WarehouseSyncBinding(LedgerRecord):
    company_id = models.CharField(max_length=64)
    warehouse_ids = models.JSONField(default=list)
    scope_signature = models.CharField(max_length=64)
    last_success_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_sync_bindings'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['ledger'], name='warehouse_sync_ledger')]


class WarehouseObjectBinding(LedgerRecord):
    """Explicit historical association. No names or document numbers are used as IDs."""
    company_id = models.CharField(max_length=64)
    kind = models.CharField(max_length=32)
    external_id = models.CharField(max_length=160)
    target_id = models.UUIDField()
    unit = models.CharField(max_length=32)
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_object_bindings'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['ledger', 'company_id', 'kind', 'external_id'], name='warehouse_object_identity'),
            models.UniqueConstraint(fields=['ledger', 'kind', 'target_id'], condition=Q(kind__in=['material', 'purchase_line']), name='warehouse_object_target')]


class WarehouseExternalFact(LedgerRecord):
    kind = models.CharField(max_length=16)
    source_key = models.CharField(max_length=160)
    source_revision = models.PositiveBigIntegerField()
    target_kind = models.CharField(max_length=32)
    target_id = models.UUIDField()
    payload = models.JSONField()

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_external_facts'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['kind', 'source_key'], name='warehouse_external_identity')]


class WarehouseSyncRun(LedgerRecord):
    status = models.CharField(max_length=16, default='queued')
    trigger = models.CharField(max_length=16, default='scheduled')
    requested_by_user_id = models.CharField(max_length=64, blank=True)
    actor_user_id = models.CharField(max_length=64, blank=True)
    is_proxy = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    lease_token = models.CharField(max_length=32, blank=True)
    lease_until = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    resource_index = models.PositiveSmallIntegerField(default=0)
    cursor = models.TextField(blank=True)
    scopes = models.JSONField(default=dict)
    success_count = models.PositiveIntegerField(default=0)
    failure_count = models.PositiveIntegerField(default=0)
    unchanged_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0, db_default=0)
    unbound_records = models.JSONField(default=list)
    errors = models.JSONField(default=list)
    pages_purge_started_at = models.DateTimeField(null=True, blank=True)
    pages_purged_at = models.DateTimeField(null=True, blank=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_sync_runs'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['ledger'], condition=Q(status__in=ACTIVE), name='warehouse_one_active_sync')]


class WarehouseSyncPage(models.Model):
    run = models.ForeignKey(WarehouseSyncRun, on_delete=models.CASCADE, related_name='pages')
    resource = models.CharField(max_length=16)
    page_key = models.CharField(max_length=64)
    items = models.JSONField()

    class Meta:
        db_table = 'warehouse_sync_pages'
        constraints = [models.UniqueConstraint(fields=['run', 'resource', 'page_key'], name='warehouse_sync_page')]
        indexes = [models.Index(fields=['run', 'id'], name='sync_page_cleanup_order')]
