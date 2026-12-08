import uuid
from django.db import models


class DesignTask(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_order_id = models.CharField(max_length=64)
    source_line_id = models.CharField(max_length=128)
    source_version = models.DateTimeField()
    source = models.JSONField(default=dict)
    pending_source = models.JSONField(default=dict, blank=True)
    pending_version = models.DateTimeField(null=True)
    assignee_id = models.CharField(max_length=64, blank=True)
    assignee_name = models.CharField(max_length=255, blank=True)
    due_date = models.DateField(null=True, blank=True)
    progress_note = models.TextField(blank=True)
    delivery_note = models.TextField(blank=True)
    status = models.CharField(max_length=16, default='pending', choices=[('pending','待接单'),('in_progress','设计中'),('completed','已完成')])
    revision = models.PositiveIntegerField(default=1)
    cycle = models.PositiveIntegerField(default=1)
    completed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', 'id']
        constraints = [models.UniqueConstraint(fields=['source_order_id','source_line_id'], name='unique_design_source_line')]
        indexes = [models.Index(fields=['assignee_id','status']), models.Index(fields=['source_order_id'])]


class Delivery(models.Model):
    task = models.ForeignKey(DesignTask, on_delete=models.PROTECT, related_name='deliveries')
    version = models.PositiveIntegerField()
    cycle = models.PositiveIntegerField()
    note = models.TextField(blank=True)
    source_snapshot = models.JSONField(default=dict)
    author_id = models.CharField(max_length=64)
    author_name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version']
        constraints = [models.UniqueConstraint(fields=['task','version'], name='unique_design_delivery_version')]


def drawing_path(instance, filename):
    return f'drawings/{instance.task_id}/{uuid.uuid4().hex}'


class Drawing(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(DesignTask, on_delete=models.PROTECT, related_name='drawings')
    delivery = models.ForeignKey(Delivery, null=True, on_delete=models.PROTECT, related_name='drawings')
    file = models.FileField(upload_to=drawing_path, max_length=255)
    name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    author_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']


class DesignAudit(models.Model):
    task = models.ForeignKey(DesignTask, on_delete=models.PROTECT, related_name='events')
    action = models.CharField(max_length=32)
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=255, blank=True)
    actor_id = models.CharField(max_length=64, blank=True)
    detail = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at','-id']
