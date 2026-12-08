"""Append-only publications and independent procurement projections."""
import uuid
from django.db import models
from django.utils import timezone


class ProcurementReleaseClock(models.Model):
    key = models.CharField(max_length=32, primary_key=True, default='v1')
    sequence = models.PositiveBigIntegerField(default=0)


class ProcurementPreparation(models.Model):
    order = models.OneToOneField('SalesOrderRecord', on_delete=models.PROTECT, related_name='procurement_preparation')
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.JSONField(default=dict)


class ProcurementRelease(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey('SalesOrderRecord', on_delete=models.PROTECT, related_name='procurement_releases')
    revision = models.PositiveBigIntegerField()
    sequence = models.PositiveBigIntegerField(unique=True)
    event_id = models.UUIDField(default=uuid.uuid4, unique=True)
    action = models.CharField(max_length=16)
    company_subject_id = models.CharField(max_length=128)
    source_order_number = models.CharField(max_length=128)
    business_signature = models.CharField(max_length=71)
    content_signature = models.CharField(max_length=71)
    snapshot = models.JSONField()
    canonical_content = models.TextField()
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order','revision'],name='proc_release_order_revision')]
        indexes = [models.Index(fields=['order','-sequence'], name='proc_release_order_sequence')]


class ProcurementReleaseCommand(models.Model):
    order = models.ForeignKey('SalesOrderRecord', on_delete=models.PROTECT)
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=71)
    release = models.ForeignKey(ProcurementRelease, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    operator = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order','operation_id'],name='proc_release_command_unique')]


class ProcurementReleaseAttachment(models.Model):
    release = models.ForeignKey(ProcurementRelease, on_delete=models.PROTECT, related_name='files')
    attachment_id = models.CharField(max_length=128)
    storage_key = models.CharField(max_length=255)
    metadata = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['release','attachment_id'],name='proc_release_attachment_unique')]


class ProcurementProjection(models.Model):
    order = models.OneToOneField('SalesOrderRecord', primary_key=True, on_delete=models.PROTECT, related_name='procurement_projection')
    document_id = models.UUIDField(null=True)
    task_id = models.UUIDField(null=True)
    task_number = models.CharField(max_length=100, blank=True)
    receipt_version = models.PositiveBigIntegerField(default=0)
    intake_version = models.PositiveBigIntegerField(default=0)
    receipt = models.JSONField(default=dict)
    intake = models.JSONField(default=dict)
    progress = models.JSONField(default=dict)
    last_reconciled_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True)


class ProcurementInboundEvent(models.Model):
    operation_id = models.UUIDField(primary_key=True)
    order = models.ForeignKey('SalesOrderRecord', on_delete=models.PROTECT, related_name='procurement_events')
    release = models.ForeignKey(ProcurementRelease, on_delete=models.PROTECT)
    result_version = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=16)
    signature = models.CharField(max_length=71)
    payload = models.JSONField()
    response = models.JSONField(default=dict)
    applied = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order','result_version'], name='proc_inbound_result_unique')]
        indexes = [models.Index(fields=['order','kind','result_version'],name='proc_inbound_order_kind')]


class ProcurementReturn(models.Model):
    id = models.UUIDField(primary_key=True)
    order = models.ForeignKey('SalesOrderRecord', on_delete=models.PROTECT, related_name='procurement_returns')
    event = models.OneToOneField(ProcurementInboundEvent, on_delete=models.PROTECT)
    version = models.PositiveBigIntegerField(default=1)
    status = models.CharField(max_length=16, default='open')
    original = models.JSONField()
    occurred_at = models.DateTimeField()
    superseded_by = models.UUIDField(null=True)
    history = models.JSONField(default=list)
    latest_resubmission = models.ForeignKey(ProcurementRelease, null=True, on_delete=models.PROTECT, related_name='+')


class ProcurementPublicationJob(models.Model):
    """Durable accepted command; superseded generations are retained for audit."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey('SalesOrderRecord', on_delete=models.PROTECT, related_name='procurement_publication_jobs')
    generation = models.PositiveBigIntegerField()
    source_signature = models.CharField(max_length=71)
    command_signature = models.CharField(max_length=71, blank=True)
    source_updated_at = models.DateTimeField()
    operator = models.JSONField(default=dict)
    status = models.CharField(max_length=24, default='pending')
    issues = models.JSONField(default=list)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    release = models.ForeignKey(ProcurementRelease, null=True, on_delete=models.PROTECT)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['order', 'generation'], name='proc_auto_order_generation')]
        indexes = [models.Index(fields=['status', 'next_attempt_at'], name='proc_auto_due'),
                   models.Index(fields=['order', '-generation'], name='proc_auto_order_latest')]
