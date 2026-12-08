from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from .field_snapshots import BusinessHeaderSnapshot, SourceAuditSnapshot, BusinessLineSnapshot, FeedingSnapshot


class ProductionTask(BusinessHeaderSnapshot, SourceAuditSnapshot, CompanyOwned):
    feeding_source_valid = models.BooleanField(default=True)
    receipt_source_valid = models.BooleanField(default=True)
    id = models.BigAutoField(primary_key=True)
    task_no = models.CharField(max_length=64, blank=True)
    workshop_external_id = models.CharField(max_length=64, null=True, blank=True)
    workshop_name = models.CharField(max_length=255, blank=True)
    task_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    owner_name = models.CharField(max_length=128, blank=True)
    source_document_status = models.CharField(max_length=32, blank=True, default='')
    source_execution_status = models.CharField(max_length=32, blank=True, default='')
    source_requisition_status = models.CharField(max_length=32, blank=True, default='')
    released_date = models.DateField(null=True, blank=True)
    released_by_user_id = models.CharField(max_length=64, blank=True, default='')
    released_by_name = models.CharField(max_length=128, blank=True, default='')
    closed_date = models.DateField(null=True, blank=True)
    closed_by_user_id = models.CharField(max_length=64, blank=True, default='')
    closed_by_name = models.CharField(max_length=128, blank=True, default='')
    plan_category = models.CharField(max_length=64, blank=True, default='')
    source_type = models.CharField(max_length=64, blank=True, default='')
    bom_category = models.CharField(max_length=64, blank=True, default='')
    note = models.TextField(blank=True, default='')
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=True)
    revision = models.PositiveIntegerField(default=1)
    business_domain = models.CharField(max_length=32, blank=True, default='production')
    department_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'production_tasks'
        indexes = [
            models.Index(fields=['task_date'], name='idx_production_tasks_date'),
            models.Index(fields=['source_document_status', 'source_execution_status'], name='idx_production_tasks__47f8a74a'),
            models.Index(fields=['released_date'], name='idx_production_tasks_released'),
            models.Index(fields=['workshop_name'], name='idx_production_tasks_workshop'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'task_no'], name='uq_production_tasks_no'),
        ]


class ProductionOutputLine(BusinessLineSnapshot, CompanyRelated):
    receipt_limit_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    qualified_output_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    id = models.BigAutoField(primary_key=True)
    production_task = models.ForeignKey('warehouse_source_documents.ProductionTask', on_delete=models.CASCADE, related_name='output_lines')
    line_no = models.IntegerField()
    source_line_id = models.CharField(max_length=64, blank=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='production_output_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    planned_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    historical_qualified_received_quantity = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    source_unreceived_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'production_output_lines'
        indexes = [
            models.Index(fields=['material'], name='idx_production_output_material'),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(receipt_limit_quantity__isnull=True) | Q(receipt_limit_quantity__gte=0, receipt_limit_quantity__lte=F('planned_quantity')), name='production_receipt_limit'),
            models.CheckConstraint(condition=Q(qualified_output_quantity__isnull=True) | Q(qualified_output_quantity__gte=0, qualified_output_quantity__lte=F('planned_quantity')), name='production_qualified_cap'),
            models.UniqueConstraint(fields=['production_task', 'line_no'], name='uq_production_output_line_no'),
            models.UniqueConstraint(fields=['production_task', 'source_line_id'], name='uq_production_output_source'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(planned_quantity__gt=0)), name='ck_production_output_values'),
            models.CheckConstraint(condition=(Q(historical_qualified_received_quantity__gte=0) & Q(source_unreceived_quantity__gte=0)), name='ck_production_output__addf79c9'),
        ]


class ProductionFeedingLine(BusinessLineSnapshot, FeedingSnapshot, CompanyRelated):
    reservation_basis = models.JSONField(default=dict, blank=True)
    id = models.BigAutoField(primary_key=True)
    production_task = models.ForeignKey('warehouse_source_documents.ProductionTask', on_delete=models.CASCADE, related_name='feeding_lines')
    line_no = models.IntegerField()
    source_line_id = models.CharField(max_length=64, blank=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='production_feeding_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    planned_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'production_feeding_lines'
        indexes = [
            models.Index(fields=['material'], name='idx_production_feedin_07ce7409'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['production_task', 'line_no'], name='uq_production_feeding_line_no'),
            models.UniqueConstraint(fields=['production_task', 'source_line_id'], name='uq_production_feeding_source'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(planned_quantity__gt=0)), name='ck_production_feeding_values'),
        ]
