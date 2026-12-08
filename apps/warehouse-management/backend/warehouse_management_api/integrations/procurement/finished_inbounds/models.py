"""Stable ownership of procurement finished-product and manual production inbounds."""
from django.db import models


class ProcurementFinishedInbound(models.Model):
    registration_id = models.UUIDField(unique=True)
    task_id = models.UUIDField()
    product_id = models.UUIDField()
    split_key = models.CharField(max_length=128, blank=True)
    connection = models.ForeignKey('warehouse_procurement.ProcurementConnection', on_delete=models.PROTECT)
    inbound_order = models.OneToOneField('warehouse_operations.InboundOrder', on_delete=models.PROTECT,
                                        related_name='procurement_finished_inbound')
    content_signature = models.CharField(max_length=64)
    source_snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'warehouse_procurement'
        db_table = 'procurement_finished_inbounds'
