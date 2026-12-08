"""Import one stable production source under the existing connection lock."""
from decimal import Decimal, InvalidOperation
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from ....application.contracts import signature
from ....application.errors import DomainError
from ....source_documents.models import ProductionTask
from ....source_documents.services.snapshots import load_source_snapshot
from ...procurement.importer import _require, _material, SERVICE_ACTOR
from ..locking import lock_connection
from .models import ProcurementProductionBinding


@transaction.atomic
def apply_source(connection_id, source):
    connection = lock_connection(connection_id)
    _require(connection.enabled and connection.company.status == '启用', '公司或采购连接已停用')
    _require(str(source.get('ledgerId')) == str(connection.ledger_id) and str(source.get('companyId')) == str(connection.company_id), '生产来源与公司账套绑定不一致')
    try:
        ident = UUID(str(source['id']))
        planned, qualified = Decimal(source['quantity']), Decimal(source['qualifiedQuantity'])
        _require(planned.is_finite() and qualified.is_finite() and 0 <= qualified <= planned and planned > 0
            and planned == planned.quantize(Decimal('.000001')) and qualified == qualified.quantize(Decimal('.000001')), '生产数量或精度无效')
    except (InvalidOperation, ValueError, TypeError, KeyError):
        raise DomainError('生产来源身份或数量无效', code='INVALID_PRODUCTION_SOURCE')
    from .receipt_limits import quantities
    qualified, receipt_limit = quantities(source, planned)
    binding, _ = ProcurementProductionBinding.objects.get_or_create(task_id=ident, defaults={'connection':connection})
    _require(binding.connection_id == connection.pk, '生产来源已属于其他公司')
    digest = signature([source, connection.version])
    if binding.applied_signature == digest and binding.status == 'ready':
        return binding
    if source.get('active') is not True:
        return block(binding, source, source.get('disabledReason') or '生产来源已失效')
    item = source.get('item') or {}
    # Production must match an administrator-established material identity.
    from ..models import ProcurementMaterialBinding
    mapped = ProcurementMaterialBinding.objects.select_related('material').filter(connection=connection, item_id=item.get('itemId')).first()
    _require(mapped and mapped.source_code == item.get('code') and mapped.source_unit == item.get('unit')
        and mapped.material.code == item.get('code') and mapped.material.unit == item.get('unit') and mapped.material.status == '启用', '生产物料未匹配已确认仓储绑定或单位不一致')
    if binding.production_task_id:
        original = binding.source_snapshot or binding.feeding_snapshot
        _require(all(source.get(k) == original.get(k) for k in ('id','number','quantity','item','revision')), '既有生产来源身份、物料、数量或版本不可更换')
        if binding.source_snapshot:
            _require(source.get('receiptBasis', 'workshop_handoff') == binding.source_snapshot.get('receiptBasis', 'workshop_handoff'),
                '既有生产来源不能切换收货依据')
    else:
        _require(not ProductionTask.objects.filter(company=connection.company, task_no=source['number']).exists(), '生产单号已被其他来源使用')
    from .feeding_importer import preserved_lines
    parent = load_source_snapshot('production', {'feedingLines':preserved_lines(binding.production_task),
        'companyId':str(connection.company_id), 'taskNo':source['number'],
        'sourceDocumentId':str(ident), 'sourceValid':True, 'receiptSourceValid':True, 'revision':1,
        'workshopExternalId':source['workshopId'], 'workshopName':source['workshopName'],
        'taskDate':source['taskDate'], 'dueDate':source['dueDate'], 'releasedDate':source['taskDate'],
        'sourceDocumentStatus':'已下达', 'sourceType':'采购车间生产', 'note':source.get('orderNumber',''),
        'lines':[{'sourceLineId':str(ident), 'materialId':str(mapped.material_id), 'materialCode':item['code'],
            'materialName':item['name'], 'unit':item['unit'], 'plannedQuantity':str(planned),
            'qualifiedOutputQuantity':str(qualified), 'receiptLimitQuantity':str(receipt_limit) if receipt_limit is not None else None,
            'historicalQualifiedReceivedQuantity':'0', 'specification':item.get('specification','')}]}, actor=SERVICE_ACTOR)
    line = parent.output_lines.select_for_update().get()
    from ....source_documents.selectors.progress import line_progress
    progress = line_progress('production_output', line)
    cap = receipt_limit if receipt_limit is not None else qualified
    _require(cap >= Decimal(progress['received']) + Decimal(progress['pending']), '生产来源收货额度低于已入库和在途占用，请核对来源')
    binding.production_task, binding.source_snapshot, binding.applied_signature = parent, source, digest
    binding.status, binding.error, binding.last_success_at = 'ready', '', timezone.now()
    binding.save()
    acknowledge(binding)
    return binding


def common(binding):
    return {'taskId':str(binding.task_id), 'ledgerId':str(binding.connection.ledger_id), 'companyId':str(binding.connection.company_id), 'splitKey':binding.source_snapshot.get('splitKey','')}


def acknowledge(binding):
    from ..outbox import enqueue
    enqueue(binding.connection, 'production_ack', str(binding.task_id), {**common(binding), 'status':binding.status,
        'error':binding.error, 'productionTaskId':str(binding.production_task_id or '')})


def block(binding, source, error):
    if binding.production_task_id:
        ProductionTask.objects.filter(pk=binding.production_task_id).update(receipt_source_valid=False,
            source_valid=bool(binding.feeding_snapshot.get('active') and not binding.feeding_error))
    binding.status, binding.error = 'blocked', str(error)[:2000]
    # Once bound, this snapshot is also the immutable material/quantity identity.
    # Invalid updates must not replace the baseline used when the source recovers.
    if not binding.production_task_id:
        binding.source_snapshot = source
    binding.save()
    acknowledge(binding)
    return binding


@transaction.atomic
def source_failed(connection_id, source, error):
    connection = lock_connection(connection_id)
    binding, _ = ProcurementProductionBinding.objects.get_or_create(task_id=source['id'], defaults={'connection':connection})
    _require(binding.connection_id == connection.pk, '生产来源已属于其他公司')
    return block(binding, source, error)
