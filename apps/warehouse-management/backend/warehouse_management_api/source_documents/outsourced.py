from django.db import models
from django.db.models import Q
from ..companies.models import CompanyOwned, CompanyRelated


from .field_snapshots import BusinessHeaderSnapshot, SourceAuditSnapshot, BusinessLineSnapshot, FeedingSnapshot


class OutsourcedOrder(BusinessHeaderSnapshot, SourceAuditSnapshot, CompanyOwned):
    outsourced_type = models.CharField(max_length=64, blank=True, default='')
    source_execution_status = models.CharField(max_length=32, blank=True, default='')
    document_no = models.CharField(max_length=100)
    supplier_name = models.CharField(max_length=255)
    order_date = models.DateField()
    due_date = models.DateField()
    source_document_id = models.CharField(max_length=128, blank=True, default='')
    source_valid = models.BooleanField(default=True)
    source_approval_flag = models.BooleanField(default=False)
    source_closed_flag = models.BooleanField(default=False)
    owner_name = models.CharField(max_length=128, blank=True, default='')
    note = models.TextField(blank=True, default='')
    revision = models.PositiveIntegerField(default=1)
    created_by_id = models.CharField(max_length=64, blank=True, default='')
    created_by_name = models.CharField(max_length=128, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outsourced_orders'
        constraints = [models.UniqueConstraint(fields=['company','document_no'], name='uq_outsourced_company_no')]


class OutsourcedOrderLine(BusinessLineSnapshot, CompanyRelated):
    outsourced_order = models.ForeignKey(OutsourcedOrder, on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveIntegerField()
    source_line_id = models.CharField(max_length=64)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT)
    material_code = models.CharField(max_length=128)
    material_name = models.CharField(max_length=255)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32)
    ordered_quantity = models.DecimalField(max_digits=20, decimal_places=6)
    unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True, default=None)
    source_amount = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'outsourced_order_lines'
        constraints = [
            models.UniqueConstraint(fields=['outsourced_order','source_line_id'], name='uq_outsourced_source_line'),
            models.UniqueConstraint(fields=['outsourced_order','line_no'], name='uq_outsourced_line_no'),
            models.CheckConstraint(condition=Q(ordered_quantity__gt=0, unit_price__gte=0), name='ck_outsourced_quantities'),
        ]


class OutsourcedFeedingLine(BusinessLineSnapshot, FeedingSnapshot, CompanyRelated):
    required_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    planned_issue_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    outsourced_order = models.ForeignKey(OutsourcedOrder, on_delete=models.CASCADE, related_name='feeding_lines')
    source_line_id = models.CharField(max_length=64)
    material = models.ForeignKey('warehouse_master_data.Material', on_delete=models.PROTECT)
    unit = models.CharField(max_length=32)
    note = models.TextField(blank=True, default='')

    class Meta:
        db_table = 'outsourced_feeding_lines'
        constraints = [models.UniqueConstraint(fields=['outsourced_order', 'source_line_id'], name='uq_outsourced_feeding_source')]
