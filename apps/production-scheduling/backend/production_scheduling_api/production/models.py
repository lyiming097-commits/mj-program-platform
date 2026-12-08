from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ItemFields, stock_quantity as qty, ref


class ProductionOrder(LedgerRecord):
    number = models.CharField(max_length=100)
    disposition = ref("MaterialDisposition", related_name="production_drafts")
    task = ref("ProductionSource", related_name="production_orders")
    workshop_id = models.CharField(max_length=128, null=True)
    status = models.CharField(max_length=32, default="draft")
    required_date = models.DateField(null=True)
    target_date_snapshot = models.JSONField(default=dict)
    progress_snapshot = models.JSONField(default=dict)
    external_revision = models.PositiveBigIntegerField(null=True)
    progress_authority = models.CharField(max_length=16, default="external")

    class Meta(LedgerRecord.Meta):
        db_table = "production_orders"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["disposition"], name="production_disposition_unique"
            ),
            models.UniqueConstraint(
                fields=["ledger", "number"], name="production_number_unique"
            ),
        ]


class ProductionLine(LedgerRecord, ItemFields):
    order = ref("ProductionOrder", related_name="lines")
    line_no = models.PositiveIntegerField(default=1)
    completed_quantity = qty(0)
    qualified_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    manual_completed_quantity = qty(0)
    manual_completion = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "production_lines"
        constraints = (
            LedgerRecord.Meta.constraints
            + ItemFields.Meta.constraints
            + [
                models.UniqueConstraint(
                    fields=["order", "line_no"], name="production_line_unique"
                ),
                models.CheckConstraint(
                    condition=Q(completed_quantity__gte=0, qualified_quantity__gte=0),
                    name="production_progress_nonnegative",
                ),
                models.CheckConstraint(
                    condition=Q(manual_completed_quantity__gte=0,
                                manual_completed_quantity__lte=models.F('quantity')),
                    name='production_manual_completion_limit',
                ),
            ]
        )
