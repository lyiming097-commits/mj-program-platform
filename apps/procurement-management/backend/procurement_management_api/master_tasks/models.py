"""Durable product-demand refresh marker and production-owned progress projection."""
from django.db import models
from ..shared.models import LedgerRecord


class ProductionMasterSource(LedgerRecord):
    product = models.OneToOneField('procurement_management_api.TaskProduct', on_delete=models.PROTECT, related_name='production_master_source')
    pending = models.BooleanField(default=True, db_index=True)
    checked_at = models.DateTimeField(null=True)
    revision = models.PositiveBigIntegerField(default=0)
    signature = models.CharField(max_length=64, blank=True)
    snapshot = models.JSONField(default=dict)
    error = models.TextField(blank=True)
    progress_revision = models.PositiveBigIntegerField(default=0)
    progress_signature = models.CharField(max_length=64, blank=True)
    progress = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_master_sources'
