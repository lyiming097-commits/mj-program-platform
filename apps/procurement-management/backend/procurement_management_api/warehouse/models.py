from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, quantity as qty, ref


class WarehouseFeedback(LedgerRecord):
    """Immutable cumulative warehouse receipt; only the explicit importer creates facts."""

    order_line = ref("PurchaseOrderLine", null=True, related_name="warehouse_feedbacks")
    production_line = ref(
        "ProductionLine", null=True, related_name="warehouse_feedbacks"
    )
    task = ref("ProcurementTask", null=True, related_name="warehouse_feedbacks")
    task_product = ref("TaskProduct", null=True, related_name="warehouse_feedbacks")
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
            models.UniqueConstraint(
                fields=["order_line", "source_revision"],
                name="warehouse_version_unique",
            ),
            models.UniqueConstraint(
                fields=["production_line", "source_revision"],
                name="warehouse_production_version",
            ),
            models.UniqueConstraint(
                fields=["task", "source_revision"], name="warehouse_task_version"
            ),
            models.UniqueConstraint(fields=['task_product', 'kind', 'source_revision'], name='warehouse_product_version'),
            models.UniqueConstraint(fields=['task_product', 'kind'], condition=Q(is_current=True, task_product__isnull=False), name='warehouse_product_current'),
            models.UniqueConstraint(
                fields=["production_line"],
                condition=Q(is_current=True, production_line__isnull=False),
                name="warehouse_production_current",
            ),
            models.UniqueConstraint(
                fields=["task"],
                condition=Q(is_current=True, task__isnull=False),
                name="warehouse_task_current",
            ),
            models.CheckConstraint(
                condition=Q(
                    kind="purchase_receipt",
                    order_line__isnull=False,
                    production_line__isnull=True,
                    task__isnull=True,
                    task_product__isnull=True,
                )
                | Q(
                    kind="production_receipt",
                    order_line__isnull=True,
                    production_line__isnull=False,
                    task__isnull=True,
                    task_product__isnull=True,
                )
                | Q(
                    kind="finished_issue",
                    order_line__isnull=True,
                    production_line__isnull=True,
                    task__isnull=False,
                    task_product__isnull=True,
                )
                | Q(
                    kind__in=['finished_receipt', 'finished_issue'],
                    order_line__isnull=True,
                    production_line__isnull=True,
                    task__isnull=True,
                    task_product__isnull=False,
                ),
                name="warehouse_target_valid",
            ),
            models.UniqueConstraint(
                fields=["order_line"],
                condition=Q(is_current=True),
                name="warehouse_current_unique",
            ),
            models.CheckConstraint(
                condition=Q(
                    received_quantity__gte=0,
                    inspected_quantity__gte=0,
                    qualified_quantity__gte=0,
                    abnormal_quantity__gte=0,
                )
                & Q(inspected_quantity__lte=F("received_quantity"))
                & (Q(inspection_required=True, qualified_quantity__lte=F('inspected_quantity')) | Q(inspection_required=False, qualified_quantity__lte=F('received_quantity')))
                & Q(abnormal_quantity__lte=F("received_quantity")),
                name="warehouse_quantity_valid",
            ),
        ]
