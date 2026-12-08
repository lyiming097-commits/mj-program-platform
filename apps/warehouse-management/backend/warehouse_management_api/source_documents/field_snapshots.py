"""Typed descriptive snapshots from the finance workbook; never posting inputs."""
from django.core.validators import MinValueValidator
from django.db import models


class BusinessHeaderSnapshot(models.Model):
    source_document_type_name = models.CharField(max_length=64, blank=True, default='')
    source_void_flag = models.BooleanField(null=True, blank=True)
    source_red_blue = models.CharField(max_length=4, blank=True, default='', choices=(('red', '红字'), ('blue', '蓝字')))
    source_posted_flag = models.BooleanField(null=True, blank=True)
    document_category = models.CharField(max_length=64, blank=True, default='')
    summary = models.TextField(blank=True, default='')
    purpose = models.CharField(max_length=500, blank=True, default='')
    acceptor_name = models.CharField(max_length=128, blank=True, default='')
    issuer_name = models.CharField(max_length=128, blank=True, default='')
    receiver_name = models.CharField(max_length=128, blank=True, default='')
    salesperson_name = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        abstract = True


class SourceAuditSnapshot(models.Model):
    source_approval_flag = models.BooleanField(null=True, blank=True)
    source_created_by_id = models.CharField(max_length=64, blank=True, default='')
    source_created_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_by_id = models.CharField(max_length=64, blank=True, default='')
    source_approved_by_name = models.CharField(max_length=128, blank=True, default='')
    source_approved_at = models.DateTimeField(null=True, blank=True)
    source_print_count = models.PositiveIntegerField(null=True, blank=True)
    department_name = models.CharField(max_length=255, blank=True, default='')
    custodian_name = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        abstract = True


class BusinessLineSnapshot(models.Model):
    auxiliary_unit = models.CharField(max_length=32, blank=True, default='')
    conversion_rate = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    auxiliary_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    planned_unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    planned_amount = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    auxiliary_attribute = models.CharField(max_length=255, blank=True, default='')
    planning_tracking_no = models.CharField(max_length=64, blank=True, default='')
    cost_object_code = models.CharField(max_length=64, blank=True, default='')
    cost_object_name = models.CharField(max_length=255, blank=True, default='')
    product_code = models.CharField(max_length=64, blank=True, default='')
    product_name = models.CharField(max_length=255, blank=True, default='')
    product_specification = models.CharField(max_length=255, blank=True, default='')
    planning_mode = models.CharField(max_length=64, blank=True, default='')
    line_note = models.TextField(blank=True, default='')

    class Meta:
        abstract = True


class FeedingSnapshot(models.Model):
    required_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    planned_issue_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    component_type = models.CharField(max_length=64, blank=True, default='')
    unit_dosage = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    standard_dosage = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    loss_rate = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    loss_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    scrap_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True, validators=[MinValueValidator(0)])
    planned_issue_date = models.DateField(null=True, blank=True)

    class Meta:
        abstract = True


class ActualSourceContext(models.Model):
    """The upstream state at registration; never read through a mutable relation."""
    source_created_by_id = models.CharField(max_length=64, blank=True, default='')
    source_created_by_name = models.CharField(max_length=128, blank=True, default='')
    source_closed_flag = models.BooleanField(null=True, blank=True)
    source_document_status = models.CharField(max_length=32, blank=True, default='')
    source_execution_status = models.CharField(max_length=32, blank=True, default='')
    source_requisition_status = models.CharField(max_length=32, blank=True, default='')
    released_date = models.DateField(null=True, blank=True)
    released_by_name = models.CharField(max_length=128, blank=True, default='')
    closed_date = models.DateField(null=True, blank=True)
    closed_by_name = models.CharField(max_length=128, blank=True, default='')
    buyer_name = models.CharField(max_length=128, blank=True, default='')
    outsourced_type = models.CharField(max_length=64, blank=True, default='')

    class Meta:
        abstract = True


SNAPSHOT_FIELDS = tuple(dict.fromkeys(field.name for base in (BusinessHeaderSnapshot, SourceAuditSnapshot, BusinessLineSnapshot, FeedingSnapshot, ActualSourceContext) for field in base._meta.fields))
EXISTING_SNAPSHOT_FIELDS = ('source_approval_flag', 'source_tax_inclusive_unit_price', 'source_price_tax_total',
                            'project_external_id', 'project_name', 'closed_by_name', 'closed_date',
                            'outsourced_type', 'source_execution_status', 'required_quantity', 'planned_issue_quantity',
                            'unit_price', 'source_amount', 'sales_method')


def snapshot_values(source, target_model):
    """Copy only identically defined fields; existing price/quantity semantics stay explicit."""
    target = {field.name: field for field in target_model._meta.fields}
    result = {}
    for name in SNAPSHOT_FIELDS + EXISTING_SNAPSHOT_FIELDS:
        if name not in target or not hasattr(source, name):
            continue
        value = getattr(source, name)
        # Nullable source text must not replace a required destination default.
        if value is None and not target[name].null and target[name].has_default():
            continue
        result[name] = value
    return result


def snapshot_representation(instance):
    from datetime import date, datetime
    from decimal import Decimal
    result = {}
    for name in SNAPSHOT_FIELDS + EXISTING_SNAPSHOT_FIELDS:
        if not hasattr(instance, name):
            continue
        value = getattr(instance, name)
        key = name.split('_')[0] + ''.join(word.title() for word in name.split('_')[1:])
        if isinstance(value, Decimal):
            value = format(value, f'.{instance._meta.get_field(name).decimal_places}f')
        elif isinstance(value, (date, datetime)):
            value = value.isoformat()
        result[key] = value
    return result
