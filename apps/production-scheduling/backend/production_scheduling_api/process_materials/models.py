"""Archive identities and local process configuration have separate lifecycles."""
from django.db import models
from ..shared.models import Record


class ProcessMaterial(Record):
    source_id = models.PositiveBigIntegerField(unique=True)
    source_updated_at = models.DateTimeField()
    snapshot = models.JSONField(default=dict)
    code = models.CharField(max_length=128, db_index=True)
    name = models.CharField(max_length=255)
    specification = models.CharField(max_length=500, blank=True)
    source_unit = models.CharField(max_length=32, blank=True)
    category = models.CharField(max_length=16, blank=True)
    active = models.BooleanField(default=True, db_index=True)
    local_unit = models.CharField(max_length=32, blank=True)
    item = models.ForeignKey('production_scheduling_api.Item', null=True, on_delete=models.PROTECT, related_name='process_material_sources')
    needs_review = models.BooleanField(default=False)
    review_reason = models.CharField(max_length=500, blank=True)

    class Meta(Record.Meta):
        db_table = 'process_material_sources'


class ProcessMaterialSyncState(models.Model):
    key = models.CharField(max_length=32, primary_key=True, default='archive')
    watermark = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    active_run = models.ForeignKey('ProcessMaterialSyncRun', null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        db_table = 'process_material_sync_state'


class ProcessMaterialSyncRun(Record):
    mode = models.CharField(max_length=16, default='incremental')
    status = models.CharField(max_length=16, default='queued', db_index=True)
    since = models.DateTimeField(null=True)
    until = models.DateTimeField(null=True)
    cursor = models.TextField(blank=True)
    catalog_version = models.CharField(max_length=64, blank=True)
    catalog_count = models.PositiveIntegerField(default=0)
    read_count = models.PositiveIntegerField(default=0)
    result = models.JSONField(default=dict)
    error = models.CharField(max_length=1000, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    restarts = models.PositiveIntegerField(default=0)
    completed_at = models.DateTimeField(null=True)

    class Meta(Record.Meta):
        db_table = 'process_material_sync_runs'


class ProcessMaterialSyncPage(models.Model):
    run = models.ForeignKey(ProcessMaterialSyncRun, on_delete=models.CASCADE, related_name='pages')
    position = models.PositiveIntegerField()
    rows = models.JSONField(default=list)

    class Meta:
        db_table = 'process_material_sync_pages'
        constraints = [models.UniqueConstraint(fields=['run', 'position'], name='process_sync_page_position')]
