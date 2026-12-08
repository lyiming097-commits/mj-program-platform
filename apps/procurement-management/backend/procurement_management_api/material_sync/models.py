from django.db import models


class MaterialSyncState(models.Model):
    source = models.CharField(max_length=32, primary_key=True, default="product-archive")
    checkpoint = models.DateTimeField(null=True)
    last_full_at = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True, default="")
    mode = models.CharField(max_length=16, blank=True, default="")
    window_since = models.DateTimeField(null=True)
    window_until = models.DateTimeField(null=True)
    cursor = models.TextField(blank=True, default="")
    counts = models.JSONField(default=dict)
    lease_owner = models.CharField(max_length=32, blank=True, default="")
    lease_until = models.DateTimeField(null=True)

    class Meta:
        app_label = "procurement_management_api"
        db_table = "material_sync_states"


class MaterialSyncBinding(models.Model):
    source_material_id = models.PositiveBigIntegerField(primary_key=True)
    item = models.OneToOneField("procurement_management_api.Item", null=True, on_delete=models.PROTECT, related_name="material_binding")
    observed_revision = models.DateTimeField()
    applied_revision = models.DateTimeField(null=True)
    source_snapshot = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default="pending")
    error_code = models.CharField(max_length=64, blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    synced_at = models.DateTimeField(null=True)

    class Meta:
        app_label = "procurement_management_api"
        db_table = "material_sync_bindings"
