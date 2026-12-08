from django.db import models


class ProcurementProductionBinding(models.Model):
    connection = models.ForeignKey('warehouse_procurement.ProcurementConnection', on_delete=models.PROTECT, related_name='production_sources')
    task_id = models.UUIDField(unique=True)
    production_task = models.OneToOneField('warehouse_source_documents.ProductionTask', on_delete=models.PROTECT, null=True)
    status = models.CharField(max_length=16, default='pending')
    error = models.TextField(blank=True, default='')
    source_snapshot = models.JSONField(default=dict)
    feeding_snapshot = models.JSONField(default=dict)
    feeding_error = models.TextField(blank=True, default='')
    feeding_revision = models.PositiveBigIntegerField(default=0)
    applied_signature = models.CharField(max_length=64, blank=True, default='')
    last_success_at = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'warehouse_procurement'
        db_table = 'procurement_production_bindings'
