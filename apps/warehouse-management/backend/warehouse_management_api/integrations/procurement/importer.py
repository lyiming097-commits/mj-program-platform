"""Apply one released contract atomically; unrelated orders can continue."""
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from ...application.actor import Actor
from ...application.contracts import signature
from ...application.errors import DomainError
from ...master_data.models import Material, Warehouse
from ...source_documents.models import PurchaseOrder, OutsourcedOrder
from ...source_documents.services.snapshots import load_source_snapshot
from .models import ProcurementConnection, ProcurementMaterialBinding, ProcurementSourceBinding
from .locking import lock_connection

SERVICE_ACTOR = Actor('service:procurement-management', '采购来源同步服务', 'service:procurement-management', '采购来源同步服务')


def _require(condition, message, code='PROCUREMENT_SOURCE_CONFLICT'):
    if not condition:
        raise DomainError(message, code=code, status_code=409)


def _material(connection, row):
    try:
        item_id = UUID(str(row.get('itemId')))
    except (ValueError, TypeError):
        raise DomainError('来源明细缺少真实采购物料ID，请先在采购关联物料', code='SOURCE_ITEM_REQUIRED')
    code, unit = row.get('code'), row.get('unit')
    _require(isinstance(code, str) and code.strip() and len(code) <= 128 and isinstance(unit, str) and unit.strip() and len(unit) <= 32, '采购物料编码或单位缺失')
    _require(isinstance(row.get('name'), str) and 0 < len(row['name']) <= 255 and len(row.get('specification', '')) <= 500, '采购物料名称或规格长度无效，禁止截断')
    from ...inventory.locking import lock_command
    from ...master_data.categories.numbering import lock_catalog
    lock_catalog()
    lock_command('global-material-code', code)
    binding = ProcurementMaterialBinding.objects.filter(connection=connection, item_id=item_id).select_related('material').first()
    if binding:
        _require(binding.source_code == code and binding.source_unit == unit and binding.material.code == code and binding.material.unit == unit, '物料编码或单位已改变，禁止自动重绑')
        from ...master_data.catalog_sync.readiness import require_usable
        require_usable(binding.material)
        return binding.material
    material = Material.objects.filter(code=code).first()
    if material:
        _require(material.unit == unit and material.status == '启用', '同编码全局物料单位或状态冲突')
        _require(not ProcurementMaterialBinding.objects.filter(connection=connection, material=material).exists(), '当前采购连接已有其他物料绑定该全局物料')
    else:
        raise DomainError('物料尚未从产品档案同步，请先补齐来源档案',code='MATERIAL_NOT_READY',status_code=409)
    from ...master_data.catalog_sync.readiness import require_usable
    require_usable(material)
    ProcurementMaterialBinding.objects.create(connection=connection, item_id=item_id, material=material, source_code=code, source_unit=unit)
    return material


@transaction.atomic
def apply_source(connection_id, source):
    connection = lock_connection(connection_id)
    _require(connection.enabled and connection.company.status == '启用', '公司或采购对接已停用')
    _require(str(connection.ledger_id) == str(source['ledgerId']), '来源账套与公司绑定不一致')
    warehouses = list(Warehouse.objects.filter(pk__in=connection.warehouse_ids, company=connection.company, status='在用'))
    _require(bool(warehouses), '没有配置有效的允许收货仓库')
    binding, _ = ProcurementSourceBinding.objects.get_or_create(order_id=source['id'], defaults={'connection':connection})
    _require(binding.connection_id == connection.pk, '采购单已绑定其他公司')
    model = PurchaseOrder if source['kind'] == 'purchase' else OutsourcedOrder
    parent = binding.purchase_order if source['kind'] == 'purchase' else binding.outsourced_order
    if source.get('active') is not True:
        if parent:
            model.objects.filter(pk=parent.pk).update(source_valid=False)
        binding.status, binding.error, binding.source_snapshot = 'blocked', source.get('disabledReason') or '来源已失效', source
        binding.save()
        from .outbox import enqueue, common_payload
        enqueue(connection, 'ack', str(binding.order_id), {**common_payload(binding), 'status':'blocked', 'error':binding.error})
        return binding
    _require(source['kind'] in ('purchase', 'outsource') and source.get('contractId') and source.get('contractVersion'), '来源合同版本缺失')
    _require(not binding.contract_id or str(binding.contract_id) == str(source['contractId']), '已绑定合同版本发生改变，原收货记录不能重绑')
    if not parent:
        _require(not model.objects.filter(company=connection.company, document_no=source['number']).exists(), '相同单号已有其他来源，不能覆盖')
    rows = source.get('lines', [])
    _require(isinstance(rows, list) and 0 < len(rows) <= 2000, '来源明细为空或超出限制')
    digest = signature([source, connection.version])
    if binding.applied_signature == digest and binding.status == 'ready':
        return binding
    lines = []
    for row in rows:
        material = _material(connection, row)
        lines.append({'sourceLineId':row['id'], 'materialId':str(material.pk), 'materialCode':row['code'], 'materialName':row['name'],
            'specification':row.get('specification', ''), 'unit':row['unit'], 'orderedQuantity':row['quantity'], 'unitPrice':row['unitPrice'], **({'sourceAmount':row['amount']} if source['kind']=='outsource' else {'priceTaxTotal':row['amount']})})
    payload = {'companyId':str(connection.company_id), 'documentNo':source['number'], 'sourceDocumentId':source['id'],
        'sourceValid':True, 'sourceApprovalFlag':True, 'sourceClosedFlag':False, 'sourceApprovedById':source.get('approvedById',''),
        'sourceApprovedByName':source.get('approvedByName',''), 'sourceApprovedAt':source.get('approvedAt'),
        'supplierName':source['supplierName'], 'orderDate':source['orderDate'], 'dueDate':source['dueDate'] or source['orderDate'],
        'revision':source['contractVersion'], 'note':source.get('note',''), 'lines':lines}
    if source['kind'] == 'purchase':
        payload.update(warehouseIds=[str(x.pk) for x in warehouses], buyerUserId=source.get('buyerUserId',''), buyerName=source.get('buyerName',''))
    parent = load_source_snapshot('purchase' if source['kind']=='purchase' else 'outsourced', payload, actor=SERVICE_ACTOR)
    binding.purchase_order = parent if source['kind']=='purchase' else None
    binding.outsourced_order = parent if source['kind']=='outsource' else None
    binding.contract_id, binding.source_snapshot, binding.applied_signature = source['contractId'], source, digest
    binding.status, binding.error, binding.last_success_at = 'ready', '', timezone.now()
    binding.save()
    from .outbox import enqueue
    enqueue(connection, 'ack', str(binding.order_id), {'orderId':str(binding.order_id), 'ledgerId':str(connection.ledger_id), 'companyId':str(connection.company_id), 'status':'ready'})
    return binding
