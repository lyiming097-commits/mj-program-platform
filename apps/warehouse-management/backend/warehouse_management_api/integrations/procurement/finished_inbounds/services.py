"""Create or correct warehouse drafts atomically with their procurement ownership."""
from uuid import UUID, uuid5, NAMESPACE_URL
from django.db import transaction
from ....application.errors import DomainError
from ....application.contracts import signature
from ....application.inbound_posting import create_inbound
from ....inventory.locking import lock_command
from ....master_data.models import Warehouse
from ..models import ProcurementConnection
from ..locking import lock_connection
from ..importer import _material
from .models import ProcurementFinishedInbound
from .facts import queue, representation


def require(condition, message, code='FINISHED_INBOUND_CONFLICT', status=409):
    if not condition:
        raise DomainError(message, code=code, status_code=status)


def scope(ledger_id, *, lock=False):
    connection = ProcurementConnection.objects.select_related('company').filter(
        ledger_id=ledger_id, enabled=True, company__status='启用').first()
    require(connection, '当前采购账套没有有效的仓储公司绑定', 'BINDING_REQUIRED')
    if lock:
        connection = lock_connection(connection.pk)
        require(connection.enabled and connection.company.status == '启用', '仓储公司或采购对接已停用', 'BINDING_REQUIRED')
    warehouses = list(Warehouse.objects.filter(pk__in=connection.warehouse_ids,
        company=connection.company, status='在用').order_by('pk'))
    require(warehouses and {str(row.pk) for row in warehouses} == set(map(str, connection.warehouse_ids)),
            '允许仓库为空、停用或不属于绑定公司', 'WAREHOUSE_SCOPE_INVALID')
    return connection, warehouses


def options(ledger_id):
    connection, warehouses = scope(ledger_id)
    return {'companyId': str(connection.company_id), 'companyName': connection.company.name,
            'warehouses': [{'id': str(row.pk), 'name': row.name} for row in warehouses]}


def lookup(ledger_id, registration_id, company_id):
    binding = ProcurementFinishedInbound.objects.select_related('connection', 'inbound_order__warehouse').filter(
        registration_id=registration_id, connection__ledger_id=ledger_id, connection__company_id=company_id).first()
    require(binding, '尚未生成该登记的仓储入库单', 'NOT_FOUND', 404)
    return representation(binding)


@transaction.atomic
def create(data, *, actor, assembly=False):
    try:
        registration, task, product = (UUID(str(data.get(key))) for key in ('registrationId', 'taskId', 'productId'))
        ledger = UUID(str(data.get('ledgerId')))
    except (ValueError, TypeError):
        raise DomainError('采购登记、任务、产品及账套 ID 无效', code='INVALID_ID') from None
    # Replay committed ownership even if configuration was disabled afterwards.
    lock_command('procurement-finished-inbound', registration)
    digest = signature(data)
    previous = ProcurementFinishedInbound.objects.select_related('connection', 'inbound_order__warehouse').filter(registration_id=registration).first()
    if previous:
        require(previous.connection.ledger_id == ledger and str(previous.connection.company_id) == str(data.get('companyId')),
                '登记已属于其他公司或账套')
        require(previous.content_signature == digest, '该登记已下推，提交内容与原单不一致', 'IDEMPOTENCY_CONFLICT')
        if assembly:
            from ....operations.models import InboundOrder
            from .manual_assembly import attach_source, validate_production
            if not previous.inbound_order.production_task_id:
                connection, warehouses = scope(ledger, lock=True)
                require(str(connection.company_id) == data['companyId'], '目标公司与账套绑定不一致', 'COMPANY_MISMATCH')
                require(any(str(row.pk) == data['warehouseId'] for row in warehouses),
                        '目标仓库不在当前账套允许范围', 'WAREHOUSE_SCOPE_INVALID')
            doc = InboundOrder.objects.select_for_update().get(pk=previous.inbound_order_id)
            previous.inbound_order = doc
            if doc.production_task_id:
                validate_production(doc, data)
            else:
                attach_source(doc, data, actor=actor)
                queue(previous)
        return representation(previous)
    connection, warehouses = scope(ledger, lock=True)
    require(str(connection.company_id) == str(data.get('companyId')), '目标公司与账套绑定不一致', 'COMPANY_MISMATCH')
    warehouse = next((row for row in warehouses if str(row.pk) == str(data.get('warehouseId'))), None)
    require(warehouse, '目标仓库不在当前账套允许范围', 'WAREHOUSE_SCOPE_INVALID')
    item = data.get('item')
    require(isinstance(item, dict), '缺少有效产品档案', 'SOURCE_ITEM_REQUIRED')
    material = _material(connection, item)
    note = data.get('note', '')
    require(isinstance(note, str), '入库备注无效')
    doc = create_inbound({'key': str(uuid5(NAMESPACE_URL, 'procurement-finished-inbound:' + str(registration))),
        'companyId': str(connection.company_id), 'warehouseId': str(warehouse.pk), 'inboundType': '其他入库',
        'date': data.get('registeredDate'), 'sourceDisplay': '采购成品入库登记', 'sourceDocumentId': str(registration),
        'partyName': data.get('handlerName', ''), 'ownerUserId': data.get('handlerUserId', ''),
        'ownerName': data.get('handlerName', ''), 'note': note,
        'zeroCostConfirmed': data.get('zeroCostConfirmed') is True,
        'lines': [{'materialId': str(material.pk), 'quantity': data.get('quantity'), 'unit': material.unit,
                   'unitCost': data.get('unitCost')}]}, actor=actor)
    doc.task_no = data.get('taskNumber', '')
    doc.save(update_fields=['task_no'])
    if assembly:
        from .manual_assembly import attach_source
        attach_source(doc, data, actor=actor)
    binding = ProcurementFinishedInbound.objects.create(registration_id=registration, task_id=task,
        product_id=product, split_key=data.get('splitKey', ''), connection=connection, inbound_order=doc,
        content_signature=digest, source_snapshot=data)
    queue(binding)
    return representation(binding)
