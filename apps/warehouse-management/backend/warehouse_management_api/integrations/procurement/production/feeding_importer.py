"""Import explicit feeding sources without granting production receipt quota."""
from decimal import Decimal
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from ....application.errors import DomainError
from ....source_documents.models import ProductionTask
from ....source_documents.services.snapshots import load_source_snapshot
from ..importer import _require, SERVICE_ACTOR
from ..locking import lock_connection
from ..models import ProcurementMaterialBinding
from ..outbox import enqueue
from .models import ProcurementProductionBinding


def preserved_lines(task):
    if not task:
        return []
    return [{'sourceLineId':x.source_line_id, 'materialId':str(x.material_id), 'materialCode':x.material_code,
        'materialName':x.material_name, 'specification':x.specification, 'unit':x.unit,
        'plannedQuantity':str(x.planned_quantity), 'reservationBasis':x.reservation_basis} for x in task.feeding_lines.all()]


def mapped_item(connection, item):
    mapped = ProcurementMaterialBinding.objects.select_related('material').filter(connection=connection, item_id=item.get('itemId')).first()
    _require(mapped and mapped.source_code == item.get('code') and mapped.source_unit == item.get('unit')
        and mapped.material.code == item.get('code') and mapped.material.unit == item.get('unit')
        and mapped.material.status == '启用', '生产投料缺少已确认的物料映射或单位不一致')
    return mapped.material


def acknowledge(binding, source):
    enqueue(binding.connection, 'feeding_ack', str(binding.task_id), {'taskId':str(binding.task_id),
        'ledgerId':str(binding.connection.ledger_id), 'companyId':str(binding.connection.company_id),
        'feedingRevision':source.get('feedingRevision'), 'status':'blocked' if binding.feeding_error else 'ready',
        'error':binding.feeding_error, 'productionTaskId':str(binding.production_task_id or '')})


@transaction.atomic
def apply_feeding_source(connection_id, source):
    connection = lock_connection(connection_id)
    _require(connection.enabled and connection.company.status == '启用', '采购连接或公司已停用')
    _require(str(source.get('ledgerId')) == str(connection.ledger_id)
        and str(source.get('companyId')) == str(connection.company_id), '投料来源与公司账套绑定不一致')
    try:
        ident = UUID(str(source['id']))
        planned = Decimal(source['quantity'])
        _require(planned.is_finite() and planned > 0 and planned == planned.quantize(Decimal('.000001')), '生产数量无效')
    except (ValueError, TypeError, KeyError, ArithmeticError):
        raise DomainError('投料来源身份或数量无效', code='INVALID_PRODUCTION_SOURCE')
    binding, _ = ProcurementProductionBinding.objects.get_or_create(task_id=ident, defaults={'connection':connection})
    _require(binding.connection_id == connection.pk, '生产来源已属于其他公司')
    try:
        incoming_revision = int(source['feedingRevision'])
        _require(incoming_revision > 0, '投料版本无效')
    except (KeyError, TypeError, ValueError):
        raise DomainError('投料版本无效', code='INVALID_PRODUCTION_SOURCE')
    if incoming_revision < binding.feeding_revision:
        return binding
    binding.feeding_revision = incoming_revision
    if source.get('active') is not True:
        return block_feeding(binding, source, source.get('disabledReason') or '投料来源已失效')
    baseline = binding.source_snapshot or binding.feeding_snapshot
    if binding.production_task_id:
        _require(all(source.get(k) == baseline.get(k) for k in ('id', 'number', 'quantity', 'item', 'revision')),
            '既有生产任务身份、物料和数量不能更换')
    output = mapped_item(connection, source.get('item') or {})
    rows = source.get('feedingLines')
    _require(isinstance(rows, list) and 0 < len(rows) <= 2000, '投料明细缺失或过多')
    lines, seen = [], set()
    for entry in rows:
        try:
            key, amount = str(UUID(str(entry['id']))), Decimal(entry['quantity'])
        except (KeyError, TypeError, ValueError, ArithmeticError):
            raise DomainError('投料明细身份或数量无效', code='INVALID_PRODUCTION_SOURCE')
        _require(key not in seen and amount.is_finite() and amount > 0 and amount == amount.quantize(Decimal('.000001')), '投料身份重复或数量无效')
        seen.add(key)
        item = entry.get('item') or {}
        material = mapped_item(connection, item)
        basis = entry.get('reservationBasis') or {}
        _require(str(basis.get('ledgerId')) == str(connection.ledger_id) and str(basis.get('companyId')) == str(connection.company_id)
            and str(basis.get('ownerKey', '')).startswith('bom:') and bool(basis.get('sourceSignature')), '预留依据与投料公司账套不一致')
        try:
            UUID(str(basis.get('taskId')))
            UUID(str(basis.get('productId')))
        except (ValueError, TypeError):
            raise DomainError('材料预留来源身份无效', code='INVALID_PRODUCTION_SOURCE')
        lines.append({'sourceLineId':key, 'materialId':str(material.pk), 'materialCode':material.code,
            'materialName':material.name, 'unit':material.unit, 'specification':material.specification,
            'plannedQuantity':str(amount), 'reservationBasis':basis})
    previous = {x['id']:x for x in binding.feeding_snapshot.get('feedingLines', [])}
    current = {x['id']:x for x in rows}
    _require(all(current.get(key) == value for key, value in previous.items()), '已发布的投料身份、用量及预留依据不能改变或删除')
    receipt = binding.source_snapshot
    from .receipt_limits import quantities
    # A failed receipt candidate may precede a valid feeding publication. Only
    # an applied receipt is entitled to supply receipt quantities to this read.
    qualified, receipt_limit = quantities(receipt, planned) if receipt and binding.applied_signature else (Decimal(0), None)
    parent = load_source_snapshot('production', {'companyId':str(connection.company_id), 'taskNo':source['number'],
        'sourceDocumentId':str(ident), 'sourceValid':True, 'feedingSourceValid':True,
        'receiptSourceValid':bool(receipt.get('active') and binding.status == 'ready'), 'revision':1,
        'workshopExternalId':source['workshopId'], 'workshopName':source['workshopName'],
        'taskDate':source['taskDate'], 'dueDate':source['dueDate'], 'releasedDate':source['taskDate'],
        'sourceDocumentStatus':'已下达', 'sourceType':'采购车间生产', 'note':source.get('orderNumber', ''),
        'lines':[{'sourceLineId':str(ident), 'materialId':str(output.pk), 'materialCode':output.code,
            'materialName':output.name, 'unit':output.unit, 'plannedQuantity':str(planned),
            'qualifiedOutputQuantity':str(qualified), 'receiptLimitQuantity':str(receipt_limit) if receipt_limit is not None else None,
            'historicalQualifiedReceivedQuantity':'0'}],
        'feedingLines':lines}, actor=SERVICE_ACTOR)
    binding.production_task, binding.feeding_snapshot, binding.feeding_error = parent, source, ''
    if not binding.source_snapshot:
        binding.status, binding.error = 'ready', ''
    binding.save()
    from ....inventory.reservations.production import reconcile_task
    reconcile_task(parent.pk, SERVICE_ACTOR)
    acknowledge(binding, source)
    return binding


def block_feeding(binding, source, error):
    try:
        revision = int(source.get('feedingRevision'))
    except (TypeError, ValueError, OverflowError):
        revision = 0
    if revision and revision < binding.feeding_revision:
        return binding
    binding.feeding_error = str(error)[:2000]
    binding.feeding_revision = max(binding.feeding_revision, revision)
    binding.save(update_fields=['feeding_error', 'feeding_revision', 'updated_at'])
    if binding.production_task_id:
        ProductionTask.objects.filter(pk=binding.production_task_id).update(feeding_source_valid=False,
            source_valid=bool(binding.source_snapshot.get('active') and binding.status == 'ready'))
        if source.get('active') is False and revision > 0:
            from ....inventory.reservations.production_lifecycle import release_task_bindings
            release_task_bindings(binding.production_task_id)
    acknowledge(binding, source)
    return binding


@transaction.atomic
def source_failed(connection_id, source, error):
    connection = lock_connection(connection_id)
    binding, _ = ProcurementProductionBinding.objects.get_or_create(task_id=source['id'], defaults={'connection':connection})
    _require(binding.connection_id == connection.pk, '生产来源已属于其他公司')
    return block_feeding(binding, source, error)
