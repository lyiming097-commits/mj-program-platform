from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ref, stock_quantity as qty


class AssemblyTarget(LedgerRecord):
    task_product = ref("SourceProduct", related_name="assembly_targets")
    split_key = models.CharField(max_length=128, blank=True, default="")
    name = models.CharField(max_length=255)
    item_code = models.CharField(max_length=128, blank=True, default="")
    model = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=32)
    required_quantity = qty()
    completed_before_first_issue = qty(0)
    manual_completed_quantity = qty(0)
    manual_completion = models.JSONField(default=dict)
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "assembly_targets"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["task_product", "split_key"], name="assembly_target_unique"),
            models.CheckConstraint(condition=Q(required_quantity__gt=0, completed_before_first_issue__gte=0), name="assembly_target_quantity"),
            models.CheckConstraint(condition=Q(manual_completed_quantity__gte=0, manual_completed_quantity__lte=models.F('required_quantity')), name='assembly_manual_completion_quantity'),
        ]


class AssemblySheet(LedgerRecord):
    notes = models.TextField(blank=True, default='')
    task = ref("ProductionSource", related_name="assembly_sheets")
    number = models.CharField(max_length=100)
    status = models.CharField(max_length=16, default="draft")
    document_date = models.DateField()
    task_type = models.CharField(max_length=16)
    purposes = models.JSONField(default=list)
    contract_name = models.CharField(max_length=255)
    order_number = models.CharField(max_length=100)
    group = ref("WorkshopResource", related_name="assembly_sheets", null=True)
    leader_user_id = models.CharField(max_length=64)
    leader_name = models.CharField(max_length=255)
    compiler_user_id = models.CharField(max_length=64)
    compiler_name = models.CharField(max_length=255)
    issued_at = models.DateTimeField(null=True)
    issued_by_user_id = models.CharField(max_length=64, blank=True, default="")
    recipient_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "assembly_sheets"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "number"], name="assembly_sheet_number_unique")]


class AssemblySheetLine(LedgerRecord):
    level_path = models.CharField(max_length=255, blank=True, default='')
    arrival_date = models.DateField(null=True)
    production_number = models.CharField(max_length=100, blank=True, default='')
    remark = models.CharField(max_length=2000, blank=True, default='')
    sheet = ref("AssemblySheet", related_name="lines")
    target = ref("AssemblyTarget", related_name="sheet_lines")
    quantity = qty()
    due_date = models.DateField()
    specification_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "assembly_sheet_lines"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["sheet", "target"], name="assembly_sheet_target_unique"), models.CheckConstraint(condition=Q(quantity__gt=0), name="assembly_sheet_line_positive")]
