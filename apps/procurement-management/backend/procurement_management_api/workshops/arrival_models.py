"""Mutable forecasts are separate from immutable production issue evidence."""
from django.db import models
from ..shared.models import LedgerRecord, ref


class ProductionArrival(LedgerRecord):
    production_line = models.OneToOneField('procurement_management_api.ProductionLine', on_delete=models.PROTECT,
        related_name='automatic_arrival')
    state = models.CharField(max_length=24, default='pending')
    arrival_date = models.DateField(null=True)
    reasons = models.JSONField(default=list)
    basis = models.JSONField(default=list)
    source_signature = models.CharField(max_length=64, blank=True)
    generation = models.PositiveBigIntegerField(default=0)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_arrivals'


class ProductionArrivalRefresh(LedgerRecord):
    task = models.OneToOneField('procurement_management_api.ProcurementTask', on_delete=models.PROTECT,
        related_name='arrival_refresh')
    generation = models.PositiveBigIntegerField(default=1)
    completed_generation = models.PositiveBigIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    retry_at = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_arrival_refreshes'
        indexes = [models.Index(fields=['retry_at', 'lease_until'], name='prod_arrival_refresh_due')]
