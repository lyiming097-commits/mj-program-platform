from django.db import models
from ..companies.models import CompanyOwned, CompanyRelated
from django.db.models import Q, F
from django.utils import timezone


from .field_snapshots import BusinessHeaderSnapshot, SourceAuditSnapshot, BusinessLineSnapshot


class SalesRequest(BusinessHeaderSnapshot, SourceAuditSnapshot, CompanyOwned):
    sales_method = models.CharField(max_length=64, blank=True, default='')
    id = models.BigAutoField(primary_key=True)
    request_no = models.CharField(max_length=64, blank=True)
    sales_order_no = models.CharField(max_length=64, blank=True)
    customer_external_id = models.CharField(max_length=64, null=True, blank=True)
    customer_name = models.CharField(max_length=255, blank=True)
    applicant_user_id = models.CharField(max_length=64, blank=True, default='')
    applicant_name = models.CharField(max_length=128, blank=True)
    request_date = models.DateField()
    current_approval_status = models.CharField(max_length=24, blank=True, default='待主管审批')
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=True)
    revision = models.BigIntegerField(default=1)
    business_domain = models.CharField(max_length=32, blank=True, default='sales')
    department_id = models.CharField(max_length=64, blank=True, default='')
    owner_user_id = models.CharField(max_length=64, blank=True, default='')
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'sales_requests'
        indexes = [
            models.Index(fields=['sales_order_no'], name='idx_sales_requests_order_no'),
            models.Index(fields=['current_approval_status', 'request_date'], name='idx_sales_requests_approval'),
            models.Index(fields=['customer_name'], name='idx_sales_requests_customer'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['company', 'request_no'], name='uq_sales_requests_no'),
            models.CheckConstraint(condition=Q(revision__gt=0), name='ck_sales_requests_revision'),
        ]


class SalesRequestLine(BusinessLineSnapshot, CompanyRelated):
    unit_price = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    source_amount = models.DecimalField(max_digits=20, decimal_places=2, null=True, blank=True)
    id = models.BigAutoField(primary_key=True)
    sales_request = models.ForeignKey('warehouse_source_documents.SalesRequest', on_delete=models.CASCADE, related_name='lines')
    line_no = models.IntegerField()
    source_line_id = models.CharField(max_length=64, blank=True)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT, related_name='sales_request_lines_material_id')
    material_code = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, blank=True)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True)
    requested_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'sales_request_lines'
        indexes = [
            models.Index(fields=['material'], name='idx_sales_request_lin_ddca6e9e'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sales_request', 'line_no'], name='uq_sales_request_line_no'),
            models.UniqueConstraint(fields=['sales_request', 'source_line_id'], name='uq_sales_request_source_line'),
            models.CheckConstraint(condition=(Q(line_no__gt=0) & Q(requested_quantity__gt=0)), name='ck_sales_request_line_values'),
        ]


class SalesRequestApproval(CompanyRelated):
    id = models.BigAutoField(primary_key=True)
    sales_request = models.ForeignKey('warehouse_source_documents.SalesRequest', on_delete=models.CASCADE, related_name='approvals')
    revision = models.BigIntegerField()
    status = models.CharField(max_length=24, blank=True)
    approver_user_id = models.CharField(max_length=64, blank=True, default='')
    approver_name = models.CharField(max_length=128, blank=True, default='')
    decided_at = models.DateTimeField(null=True, blank=True)
    opinion = models.TextField(blank=True, default='')
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = 'sales_request_approvals'
        indexes = [
            models.Index(fields=['sales_request', 'recorded_at'], name='idx_sales_request_app_bd7fdb33'),
            models.Index(fields=['status', 'decided_at'], name='idx_sales_request_app_105478c6'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['sales_request', 'revision'], name='uq_sales_request_approval_rev'),
            models.CheckConstraint(condition=Q(revision__gt=0), name='ck_sales_approval_revision'),
        ]
