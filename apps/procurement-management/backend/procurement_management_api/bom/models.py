from django.db import models
from django.db.models import Q, F
from ..shared.models import Record, LedgerRecord, ItemFields, stock_quantity as qty, ref

ACTIONS = [
    "reserve",
    "transfer",
    "purchase",
    "production",
    "outsource",
    "hold",
    "exception",
]


class BomRun(LedgerRecord):
    task_product = ref("TaskProduct", related_name="bom_runs")
    split_key = models.CharField(max_length=128, blank=True, default="")
    run_no = models.PositiveIntegerField()
    source_signature = models.CharField(max_length=128)
    product_quantity = qty()
    missing_bom = models.BooleanField(default=False)
    source_product_archive_id = models.PositiveBigIntegerField(null=True)
    source_product_code = models.CharField(max_length=128, blank=True, default="")
    source_bom_revision = models.CharField(max_length=128, blank=True, default="")
    bom_source_snapshot = models.JSONField(default=dict)
    source_cache_status = models.CharField(max_length=16, default="fresh")
    confirmed_at = models.DateTimeField(null=True)
    confirmation_note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "bom_runs"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["task_product", "run_no"], name="bom_run_unique"
            ),
            models.CheckConstraint(
                condition=Q(product_quantity__gt=0), name="bom_run_quantity_positive"
            ),
        ]


class BomRunLine(LedgerRecord, ItemFields):
    run = ref("BomRun", related_name="lines")
    parent_line = ref("BomRunLine", null=True)
    line_no = models.PositiveIntegerField()
    source_node_id = models.CharField(max_length=128, blank=True, default="")
    source_level_path = models.CharField(max_length=255, blank=True, default="")
    source_snapshot = models.JSONField(default=dict)
    source_type = models.CharField(max_length=16)
    available_own_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    available_other_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    pending_inspection_quantity = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    shortage_quantity = qty(0)
    suggested_action = models.CharField(max_length=16)
    stock_snapshot = models.JSONField(default=list)

    class Meta(LedgerRecord.Meta):
        db_table = "bom_run_lines"
        constraints = (
            LedgerRecord.Meta.constraints
            + ItemFields.Meta.constraints
            + [
                models.UniqueConstraint(
                    fields=["run", "line_no"], name="run_line_unique"
                ),
                models.UniqueConstraint(
                    fields=["ledger", "run", "id"], name="run_line_parent"
                ),
                models.CheckConstraint(
                    condition=Q(
                        available_own_quantity__gte=0,
                        available_other_quantity__gte=0,
                        pending_inspection_quantity__gte=0,
                        shortage_quantity__gte=0,
                    ),
                    name="run_stock_nonnegative",
                ),
            ]
        )


class MaterialDisposition(LedgerRecord):
    source_key = models.CharField(max_length=128)
    bom_run_line = ref("BomRunLine", related_name="dispositions")
    action = models.CharField(max_length=16, choices=[(x, x) for x in ACTIONS])
    quantity = qty()
    extra_stock_quantity = qty(0)
    target_ledger = ref("Ledger", null=True, related_name="+")
    note = models.TextField(blank=True, default="")
    confirmed_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "material_dispositions"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["source_key", "action"], name="disposition_source_action_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=0, extra_stock_quantity__gte=0),
                name="disposition_quantity_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(action__in=ACTIONS), name="disposition_action_valid"
            ),
            models.CheckConstraint(
                condition=~Q(action="transfer")
                | (Q(target_ledger__isnull=False) & ~Q(target_ledger=F("ledger"))),
                name="disposition_transfer_ledger",
            ),
        ]
