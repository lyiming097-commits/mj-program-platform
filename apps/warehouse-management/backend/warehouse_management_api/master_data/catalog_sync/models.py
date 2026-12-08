from django.db import models


class CatalogSyncState(models.Model):
    source = models.CharField(max_length=32, primary_key=True, default='product-archive')
    activated_at = models.DateTimeField(null=True)
    checkpoint = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    last_full_at = models.DateTimeField(null=True)
    last_error = models.TextField(blank=True, default='')
    mode = models.CharField(max_length=16, blank=True, default='')
    window_since = models.DateTimeField(null=True)
    window_until = models.DateTimeField(null=True)
    page_revision = models.DateTimeField(null=True)
    page_source_id = models.PositiveBigIntegerField(null=True)
    catalog_version = models.CharField(max_length=64, blank=True, default='')
    processed_count = models.PositiveIntegerField(default=0)
    cursor = models.TextField(blank=True, default='')
    lease_owner = models.CharField(max_length=32, blank=True, default='')
    lease_until = models.DateTimeField(null=True)
    counts = models.JSONField(default=dict)

    class Meta:
        app_label = 'warehouse_master_data'
        db_table = 'material_catalog_sync_state'


class CatalogMaterialBinding(models.Model):
    source_material_id = models.PositiveBigIntegerField(primary_key=True)
    material = models.OneToOneField('warehouse_master_data.Material', on_delete=models.PROTECT,
                                   null=True, related_name='catalog_binding')
    observed_revision = models.DateTimeField()
    applied_revision = models.DateTimeField(null=True)
    source_snapshot = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default='pending')
    error_code = models.CharField(max_length=64, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    synced_at = models.DateTimeField(null=True)

    class Meta:
        app_label = 'warehouse_master_data'
        db_table = 'material_catalog_bindings'
