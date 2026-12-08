from django.db import models
from django.db.models import Q
from ...shared.models import LedgerRecord, ref

ACTIVE = ('preparing', 'prepared', 'staged', 'confirming', 'compensating', 'blocked')


class WarehouseReservationHistory(LedgerRecord):
    """Historical reconciliation only; reservations are mandatory for every ledger."""
    audit_signature = models.CharField(max_length=64, blank=True)
    activated_at = models.DateTimeField(null=True)
    cutover_key = models.UUIDField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_reservation_history'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['ledger'], name='warehouse_reservation_history_ledger')]


class WarehouseReservationOwner(LedgerRecord):
    task = ref('ProcurementTask')
    product = ref('TaskProduct')
    owner_key = models.CharField(max_length=160)
    split_key = models.CharField(max_length=128, blank=True)
    source_signature = models.CharField(max_length=64)
    remote_id = models.CharField(max_length=64, blank=True)
    remote_version = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=32, default='pending')
    facts = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_reservation_owners'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['ledger', 'owner_key'], name='warehouse_reservation_owner_key')]


class WarehouseReservationCommand(LedgerRecord):
    task = ref('ProcurementTask', null=True)
    signature = models.CharField(max_length=64)
    status = models.CharField(max_length=24, default='preparing')
    operation = models.CharField(max_length=32)
    operation_data = models.JSONField(default=dict)
    payload = models.JSONField()
    operator = models.JSONField()
    local_result = models.JSONField(default=dict)
    remote_result = models.JSONField(default=dict)
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'warehouse_reservation_commands'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['task'],
            condition=Q(status__in=ACTIVE), name='warehouse_reservation_active_task')]
