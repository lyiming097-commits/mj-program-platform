from django.db import models
from django.db.models import Q, F
from ..shared.models import Record, LedgerRecord, ItemFields, ref, stock_quantity as qty

class WarehouseFeedback(LedgerRecord):
    """Immutable cumulative warehouse receipt; only the explicit importer creates facts."""

    production_line = ref(
        "ProductionLine", null=True, related_name="warehouse_feedbacks"
    )
    task = ref("ProductionSource", null=True, related_name="warehouse_feedbacks")
    task_product = ref("SourceProduct", null=True, related_name="warehouse_feedbacks")
    kind = models.CharField(max_length=32, default="purchase_receipt")
    source_app = models.CharField(max_length=100)
    external_id = models.CharField(max_length=160)
    source_revision = models.PositiveBigIntegerField()
    received_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    inspected_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    qualified_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    abnormal_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    inspection_required = models.BooleanField(default=True)
    status = models.CharField(max_length=32)
    as_of = models.DateTimeField()
    source_snapshot = models.JSONField(default=dict)
    is_current = models.BooleanField(default=True)

    class Meta(LedgerRecord.Meta):
        db_table = "warehouse_feedbacks"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['source_app','external_id','source_revision'], name='receipt_source_version'),
            models.CheckConstraint(condition=Q(received_quantity__gte=0, inspected_quantity__gte=0,
                qualified_quantity__gte=0, abnormal_quantity__gte=0)
                & Q(inspected_quantity__lte=F('received_quantity'))
                & Q(qualified_quantity__lte=F('received_quantity')), name='receipt_quantities')]
