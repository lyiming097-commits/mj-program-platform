from ...application.errors import DomainError
from .models import ProcurementSourceBinding


def require_local_source(source, warehouse=None):
    if source._meta.model_name == 'productiontask':
        from .production.models import ProcurementProductionBinding
        binding = ProcurementProductionBinding.objects.filter(production_task=source).select_related('connection').first()
        if binding:
            _require_binding(binding, warehouse)
        else:
            from .finished_inbounds.models import ProcurementFinishedInbound
            manual = ProcurementFinishedInbound.objects.filter(inbound_order__production_task=source).select_related('connection').first()
            if manual:
                if warehouse is None:
                    raise DomainError('该人工装配来源已自动生成入库单，请在原入库单核对实收并办理上架',
                                      code='ASSEMBLY_INBOUND_ALREADY_DISPATCHED', status_code=409)
                if not manual.connection.enabled or manual.connection.company.status != '启用':
                    raise DomainError('采购对接已停用', code='PROCUREMENT_SOURCE_BLOCKED', status_code=409)
                if warehouse and str(warehouse.pk) != manual.source_snapshot['warehouseId']:
                    raise DomainError('人工装配来源必须沿用原下推仓库', code='INVALID_WAREHOUSE_SCOPE')
                from .finished_inbounds.manual_assembly import validate_production
                validate_production(manual.inbound_order, manual.source_snapshot)
        return
    field = {'purchaseorder':'purchase_order', 'outsourcedorder':'outsourced_order'}.get(source._meta.model_name)
    if not field:
        return
    binding = ProcurementSourceBinding.objects.filter(**{field:source}).select_related('connection').first()
    if not binding:
        return
    _require_binding(binding, warehouse)


def _require_binding(binding, warehouse):
    if binding.status != 'ready' or not binding.connection.enabled:
        raise DomainError(binding.error or '采购对接已停用或尚未同步，请先处理同步问题', code='PROCUREMENT_SOURCE_BLOCKED', status_code=409)
    if warehouse and str(warehouse.pk) not in set(map(str, binding.connection.warehouse_ids)):
        raise DomainError('所选仓库不在当前采购对接允许收货范围', code='INVALID_WAREHOUSE_SCOPE')
