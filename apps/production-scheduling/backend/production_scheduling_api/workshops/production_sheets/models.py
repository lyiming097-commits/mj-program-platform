"""Production documents and their explicitly issued execution records."""
from django.db import models
from ...shared.models import LedgerRecord, ItemFields, ref


class ProductionTaskSheet(LedgerRecord):
    task = ref('ProductionSource', related_name='production_task_sheets')
    workshop = ref('Workshop', related_name='production_task_sheets')
    number = models.CharField(max_length=100)
    document_date = models.DateField()
    contract_name = models.CharField(max_length=255)
    order_number = models.CharField(max_length=100)
    leader_user_id = models.CharField(max_length=64)
    leader_name = models.CharField(max_length=255)
    compiler_user_id = models.CharField(max_length=64)
    compiler_name = models.CharField(max_length=255)
    task_type = models.CharField(max_length=16)
    purposes = models.JSONField(default=list)
    notes = models.TextField(blank=True, default='')
    issued_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'production_task_sheets'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['ledger', 'number'], name='production_task_sheet_number_unique'),
        ]


class ProductionSheetExecution(models.Model):
    line = ref('ProductionTaskSheetLine', related_name='issued_executions')
    task = models.OneToOneField('production_scheduling_api.WorkshopTask',
        on_delete=models.PROTECT, related_name='production_sheet_execution')

    class Meta:
        db_table = 'production_sheet_executions'


class ProductionTaskSheetLine(LedgerRecord, ItemFields):
    sheet = ref('ProductionTaskSheet', related_name='lines')
    production_line = ref('ProductionLine', related_name='document_lines')
    line_no = models.PositiveIntegerField()
    level_path = models.CharField(max_length=255, blank=True, default='')
    arrival_date = models.DateField(null=True)
    production_number = models.CharField(max_length=100)
    due_date = models.DateField()
    remark = models.CharField(max_length=2000, blank=True, default='')

    class Meta(LedgerRecord.Meta):
        db_table = 'production_task_sheet_lines'
        ordering = ['line_no', 'id']
        constraints = LedgerRecord.Meta.constraints + ItemFields.Meta.constraints + [
            models.UniqueConstraint(fields=['sheet', 'line_no'], name='production_sheet_line_no_unique'),
            models.UniqueConstraint(fields=['sheet', 'production_line'], name='production_sheet_source_unique'),
        ]
