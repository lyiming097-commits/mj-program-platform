"""An associated draft must keep the company, warehouse and material frozen at dispatch."""
from ....application.errors import DomainError
from .models import ProcurementFinishedInbound


def validate_source(doc):
    binding = ProcurementFinishedInbound.objects.select_related('connection').filter(inbound_order=doc).first()
    if not binding:
        return
    source = binding.source_snapshot
    lines = list(doc.lines.select_related('material'))
    valid = (str(doc.company_id) == source['companyId'] and str(doc.warehouse_id) == source['warehouseId']
        and binding.connection.enabled and str(doc.warehouse_id) in set(map(str, binding.connection.warehouse_ids))
        and len(lines) == 1 and lines[0].material.code == source['item']['code'] and lines[0].unit == source['item']['unit'])
    if not valid:
        raise DomainError('采购成品入库登记的公司、仓库或物料关联已变化，请先核对原下推记录',
                          code='FINISHED_INBOUND_SOURCE_CONFLICT', status_code=409)
    if doc.production_task_id:
        from .manual_assembly import validate_production
        validate_production(doc, source)
