from warehouse_management_api.source_documents.outsourced import OutsourcedFeedingLine
from warehouse_management_api.master_data.models import Material
from ...application.common import get_object
from ...application.errors import DomainError
from ...companies.scope import assert_same_company
from ...application.validation import validate_resource


def load_feeding_lines(source, rows):
    if not isinstance(rows,list) or len(rows)>2000:raise DomainError('委外用料格式无效',code='INVALID_LINES')
    seen=set()
    for row in rows:
        if not isinstance(row,dict):raise DomainError('委外用料格式无效',code='INVALID_LINES')
        ident=str(row.get('sourceLineId','')).strip()
        if not ident or len(ident)>64 or ident in seen:raise DomainError('委外用料来源行缺失或重复',code='INVALID_LINES')
        seen.add(ident)
        material=get_object(Material,row.get('materialId'));assert_same_company(source,material)
        unit=row.get('unit',material.unit)
        if unit!=material.unit:raise DomainError('委外用料单位不一致',code='UNIT_CONVERSION_UNSUPPORTED')
        line=OutsourcedFeedingLine.objects.filter(outsourced_order=source,source_line_id=ident).first()
        if line and (line.material_id!=material.pk or line.unit!=unit):raise DomainError('已有委外用料的物料、单位不可修改',code='SOURCE_BASELINE_IMMUTABLE',status_code=409)
        validate_resource(OutsourcedFeedingLine, {**row, 'outsourcedOrderId': source.pk,
                          'companyId': str(source.company_id), 'unit': unit}, instance=line).save()
    if OutsourcedFeedingLine.objects.filter(outsourced_order=source).exclude(source_line_id__in=seen).exists():raise DomainError('已有委外用料不能隐式删除',code='SOURCE_RECONCILIATION_REQUIRED',status_code=409)
