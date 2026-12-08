"""App-owned mapping, inbox/checkpoint and transactional delivery records."""
import uuid
from django.db import models
from django.utils import timezone
from ..shared.models import ref


class CommerceLedgerMapping(models.Model):
    company_subject_id = models.CharField(max_length=128, unique=True)
    ledger = ref('Ledger')
    updated_at = models.DateTimeField(auto_now=True)
    updated_by_user_id = models.CharField(max_length=64)


class CommerceSyncState(models.Model):
    key = models.CharField(max_length=32, primary_key=True, default='v1')
    enabled = models.BooleanField(default=False)
    initialized = models.BooleanField(default=False)
    checkpoint = models.PositiveBigIntegerField(default=0)
    cursor = models.TextField(blank=True)
    snapshot_sequence = models.PositiveBigIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    manual_requested_generation = models.PositiveBigIntegerField(default=0)
    manual_active_generation = models.PositiveBigIntegerField(default=0)
    manual_completed_generation = models.PositiveBigIntegerField(default=0)
    manual_needs_fresh_page = models.BooleanField(default=False)
    manual_apply_through = models.DateTimeField(null=True)


class CommerceSource(models.Model):
    source_order_id = models.UUIDField(primary_key=True)
    ledger = ref('Ledger', null=True)
    document = models.OneToOneField('DemandDocument', on_delete=models.PROTECT, null=True, related_name='commerce_source')
    task = models.OneToOneField('ProcurementTask', on_delete=models.PROTECT, null=True, related_name='commerce_source')
    applied_release_id = models.UUIDField(null=True)
    applied_revision = models.PositiveBigIntegerField(default=0)
    applied_signature = models.CharField(max_length=71, blank=True)
    snapshot = models.JSONField(default=dict)
    result_version = models.PositiveBigIntegerField(default=0)
    intake_version = models.PositiveBigIntegerField(default=0)
    intake_status = models.CharField(max_length=32, blank=True)
    latest_review = models.JSONField(default=dict)
    current_return_id = models.UUIDField(null=True)
    progress_version = models.PositiveBigIntegerField(default=0)
    progress = models.JSONField(default=dict)
    progress_signature = models.CharField(max_length=71, blank=True)
    as_of = models.DateTimeField(null=True)
    progress_checked_at = models.DateTimeField(null=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)


class CommerceInbox(models.Model):
    release_id = models.UUIDField(primary_key=True)
    source_order_id = models.UUIDField(db_index=True)
    revision = models.PositiveBigIntegerField()
    event_id = models.UUIDField(null=True, unique=True)
    sequence = models.PositiveBigIntegerField(null=True)
    summary = models.JSONField(default=dict)
    snapshot = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='pending')
    error = models.JSONField(default=dict)
    attachments = models.JSONField(default=list)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['source_order_id','revision'], name='commerce_inbox_revision_unique')]
        indexes = [models.Index(fields=['status','next_attempt_at'],name='commerce_inbox_pending')]


class CommerceLineMapping(models.Model):
    source = models.ForeignKey(CommerceSource, on_delete=models.PROTECT, related_name='lines')
    source_line_id = models.CharField(max_length=128)
    source_contract_line_id = models.CharField(max_length=128)
    demand_line = models.OneToOneField('DemandLine', on_delete=models.PROTECT, related_name='commerce_line', null=True)
    task_product = models.OneToOneField('TaskProduct', on_delete=models.PROTECT, related_name='commerce_line', null=True)
    snapshot = models.JSONField()
    active = models.BooleanField(default=True)
    progress = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['source','source_line_id'],name='commerce_line_identity_unique')]


class CommerceDelivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    source = models.ForeignKey(CommerceSource, on_delete=models.PROTECT, related_name='deliveries')
    kind = models.CharField(max_length=16)
    result_version = models.PositiveBigIntegerField()
    payload = models.JSONField()
    status = models.CharField(max_length=16, default='pending')
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    error = models.TextField(blank=True)
    delivered_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['source','result_version'],name='commerce_result_version_unique')]
        indexes = [models.Index(fields=['status','next_attempt_at'],name='commerce_delivery_pending')]


class CommerceReturn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4)
    source = models.ForeignKey(CommerceSource, on_delete=models.PROTECT, related_name='returns')
    delivery = models.OneToOneField(CommerceDelivery, on_delete=models.PROTECT)
    original = models.JSONField()
    status = models.CharField(max_length=16, default='open')
    version = models.PositiveBigIntegerField(default=1)
    resubmissions = models.JSONField(default=list)
    superseded_by = models.UUIDField(null=True)
    occurred_at = models.DateTimeField(default=timezone.now)


class CommerceCommand(models.Model):
    task = ref('ProcurementTask')
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=71)
    result = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['task','operation_id'],name='commerce_command_unique')]
