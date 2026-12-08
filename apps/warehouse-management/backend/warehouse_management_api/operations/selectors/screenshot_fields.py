"""Query paths for the workbook's typed descriptive fields.

None means a known field is unavailable for this kind, so it cannot match. It
does not silently fall back to a similarly named field on another document.
"""
import re
from django.db import models
from ...source_documents.field_snapshots import SNAPSHOT_FIELDS, EXISTING_SNAPSHOT_FIELDS

SNAPSHOT_NAMES = set(SNAPSHOT_FIELDS + EXISTING_SNAPSHOT_FIELDS) | {
    'source_document_status', 'source_execution_status', 'source_requisition_status',
    'source_closed_flag', 'released_date', 'released_by_name', 'created_by_name', 'owner_name',
    'tax_inclusive_unit_price', 'price_tax_total', 'supplier_name', 'buyer_name', 'stock_posted',
}


def screenshot_path(group, key):
    if key == 'stockPosted' and group.model._meta.model_name == 'transferorder':
        return 'dispatched', models.BooleanField()
    if key == 'warehouseReviewFlag':
        return ('_warehouse_review_flag', models.BooleanField()) if group.model._meta.model_name in ('outboundorder', 'transferorder') else ('', None)
    name = re.sub(r'(?<!^)(?=[A-Z])', '_', key).lower()
    if name not in SNAPSHOT_NAMES:
        return None
    fields = {field.name: field for field in group.model._meta.fields}
    if name in fields:
        return name, fields[name]
    relation = group.model._meta.get_field(group.lines)
    line_fields = {field.name: field for field in relation.related_model._meta.fields}
    if name in line_fields:
        return group.lines + '__' + name, line_fields[name]
    return '', None


def screenshot_condition(path, field, value):
    from django.db.models import Q
    from ...application.contracts import parse_decimal
    from ...application.errors import DomainError
    if isinstance(field, models.BooleanField):
        if value in ('unknown', '未提供'):
            return Q(**{path + '__isnull': True})
        if value not in (True, False, 'true', 'false', '1', '0', '是', '否', '已审核', '未审核', '作废', '正常'):
            raise DomainError('标志筛选值无效', code='INVALID_FILTER')
        boolean = value in (True, 'true', '1', '是', '已审核', '作废')
        return Q(**{path: boolean})
    if isinstance(field, (models.DecimalField, models.IntegerField)):
        try:
            numeric = parse_decimal(value, places=getattr(field, 'decimal_places', 0))
        except DomainError:
            raise DomainError('数值筛选格式无效', code='INVALID_FILTER') from None
        return Q(**{path: numeric})
    if isinstance(field, (models.DateField, models.DateTimeField)):
        from ...application.contracts import parse_date
        parsed = parse_date(value)
        return Q(**{path + ('__date' if isinstance(field, models.DateTimeField) else ''): parsed})
    return Q(**{path + '__icontains': value})
