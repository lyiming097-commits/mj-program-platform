"""Immutable upstream demand, stock-free preparation and actual issue confirmation."""
from collections import defaultdict
from decimal import Decimal
import hashlib
import json

from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryBalance
from warehouse_management_api.master_data.models import Warehouse
from warehouse_management_api.operations.models import OutboundOrder, OutboundOrderLine, ProductionRequisition, ProductionRequisitionEvent, ProductionRequisitionLine
from warehouse_management_api.source_documents.models import ProductionFeedingLine, ProductionTask
from ..inventory.locking import lock_command
from ..companies.scope import validate_payload_company, assert_same_company
from ..source_documents.selectors.progress import line_progress
from ..source_documents.eligibility import require_source_eligible
from .contracts import command_key, parse_decimal, document_no, assert_version
from .errors import DomainError
from .common import business_time, creator, get_object, require_state, require_active, record_event
from .outbound_posting import post_outbound_lines


def validate_task(task, doc=None):
    assert_same_company(task)
    require_source_eligible(task, 'outbound')
    if doc and doc.source_revision is not None and doc.source_revision != task.revision:
        raise DomainError('生产任务版本已变化，请重新核对来源', code='REVISION_CONFLICT', status_code=409)


def selected_balance(doc, line, balance_id):
    balance = get_object(InventoryBalance, balance_id)
    assert_same_company(doc, balance)
    require_active(balance.warehouse, balance.material, balance.location)
    if balance.warehouse_id != doc.warehouse_id or balance.material_id != line.feeding_line.material_id or balance.material.unit != line.feeding_line.unit:
        raise DomainError('备货批次与仓库、物料或单位不一致', code='SOURCE_LINE_MISMATCH')
    return balance


@transaction.atomic
def save_requisition(payload, *, actor, version):
    from ..companies.scope import get_company
    get_company(payload.get('companyId'), required=True, active=True, lock=True)
    task = get_object(ProductionTask, payload.get('taskId'), lock=True)
    validate_payload_company(payload, task, required=True)
    validate_task(task)
    warehouse = get_object(Warehouse, payload.get('warehouseId'))
    assert_same_company(task, warehouse)
    if warehouse.status != '在用':
        raise DomainError('仓库已停用', code='RESOURCE_INACTIVE')
    existing = payload.get('id')
    if existing:
        doc = get_object(ProductionRequisition, existing, lock=True)
        assert_same_company(doc, task)
        require_state(doc, ('草稿', '待补领'))
        assert_version(str(doc.revision), str(version))
        if doc.production_task_id != task.pk:
            raise DomainError('领料来源不可更换', code='SOURCE_LINE_MISMATCH')
        validate_task(task, doc)
    else:
        from ..source_documents.field_snapshots import snapshot_values
        doc = ProductionRequisition(production_task=task, requisition_no=document_no('LL'), source_revision=task.revision, **creator(actor), **snapshot_values(task, ProductionRequisition))
    rows = payload.get('lines')
    if not isinstance(rows, list) or not rows or len(rows) > 2000:
        raise DomainError('请选择生产投料明细', code='INVALID_LINES')
    entries = {str(line.pk): line for line in doc.lines.all()} if existing else {}
    demands = {line.feeding_line_id:line.requested_quantity for line in entries.values()}
    next_number = max((line.line_no for line in entries.values()),default=0)+1
    seen = set()
    pairs = set()
    pending = defaultdict(lambda:Decimal('0'))
    doc.warehouse = warehouse
    doc.requisition_date = business_time(payload.get('date')).date()
    doc.receiver_name = str(payload.get('receiverName', doc.receiver_name or '')).strip()
    if len(doc.receiver_name) > 128:
        raise DomainError('领料人名称过长', code='INVALID_RECEIVER')
    doc.note = str(payload.get('note', doc.note or ''))
    if 'ownerName' in payload:
        owner = creator(actor, payload)
        doc.owner_name, doc.owner_user_id = owner['owner_name'], owner['owner_user_id']
    if existing:
        doc.revision += 1
    doc.save()
    from .document_descriptions import save_descriptions
    save_descriptions(doc, payload)
    for index, row in enumerate(rows, 1):
        feeding = get_object(ProductionFeedingLine, row.get('feedingLineId'))
        if feeding.production_task_id != task.pk:
            raise DomainError('投料明细不属于该生产任务', code='SOURCE_LINE_MISMATCH')
        if feeding.reservation_basis and not doc.procurement_generated:
            raise DomainError('采购预留投料请办理自动生成的领料单；未覆盖需求等待补领', code='PROCUREMENT_SOURCE_MANAGED', status_code=409)
        require_active(warehouse, feeding.material)
        line = entries.get(str(row.get('id')))
        if row.get('id') and (not line or line.feeding_line_id!=feeding.pk or line.pk in seen):
            raise DomainError('领料行 ID 无效或重复',code='SOURCE_LINE_MISMATCH')
        if line is None:
            if doc.procurement_generated:
                raise DomainError('预留关联明细由材料计划生成，不能另增或拆分批次', code='PROCUREMENT_SOURCE_MANAGED', status_code=409)
            remaining = demands.get(feeding.pk,Decimal(line_progress('production_feeding', feeding.pk)['remaining']))
            if remaining <= 0:
                raise DomainError('该投料已无剩余需求', code='SOURCE_QUANTITY_EXCEEDED', status_code=409)
            demands[feeding.pk]=remaining
            from ..source_documents.field_snapshots import snapshot_values
            line = ProductionRequisitionLine(requisition=doc, feeding_line=feeding, line_no=next_number, requested_quantity=remaining, **snapshot_values(feeding, ProductionRequisitionLine))
            next_number+=1
        supplied = row.get('requestedQuantity', row.get('quantity'))
        if supplied is not None and parse_decimal(supplied) != line.requested_quantity:
            raise DomainError('需求数量来自生产投料，不可修改；请填写备货数量', code='SOURCE_DEMAND_IMMUTABLE')
        prepared = parse_decimal(row.get('preparedQuantity', line.prepared_quantity))
        if prepared < line.actual_issued_quantity or prepared > line.requested_quantity:
            raise DomainError('累计备货须介于已实领与需求数量之间', code='INVALID_QUANTITY')
        line.prepared_quantity = prepared
        line.unissued_reason = str(row.get('unissuedReason', line.unissued_reason or ''))
        line.balance = selected_balance(doc, line, row['balanceId']) if row.get('balanceId') else None
        if line.balance_id:
            pair=(feeding.pk,line.balance_id)
            if pair in pairs:raise DomainError('同一物料与批次不可重复，请拆分到其他批次',code='INVALID_LINES')
            pairs.add(pair)
        if doc.procurement_generated and line.pk:
            from ..inventory.reservations.production import credit
            if line.prepared_quantity - line.actual_issued_quantity > credit(line):
                raise DomainError('备货超过本单关联的材料预留', code='RESERVATION_MISMATCH', status_code=409)
            if line.reservation_bindings.exclude(allocation__balance_id=line.balance_id).exists():
                raise DomainError('预留领料的库存批次不能改绑', code='RESERVATION_MISMATCH', status_code=409)
        if prepared > line.actual_issued_quantity and not line.balance:
            raise DomainError('备货前请选择库存批次', code='INVENTORY_SELECTION_REQUIRED')
        line.save()
        seen.add(line.pk)
        pending[feeding.pk]+=line.prepared_quantity-line.actual_issued_quantity
    for feeding_id,quantity in pending.items():
        if quantity>Decimal(line_progress('production_feeding',feeding_id)['remaining']):raise DomainError('合计备货超过来源剩余需求',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
    for line in entries.values():
        if line.pk not in seen:
            if line.reservation_bindings.exists():
                raise DomainError('预留关联明细不能删除，请从采购取消或调整剩余材料需求', code='RESOURCE_REFERENCED')
            if line.actual_issued_quantity or line.outbound_order_lines_production_requisition_line_id.exists():
                raise DomainError('已有实领记录的明细不可删除', code='RESOURCE_REFERENCED')
            line.delete()
    record_event(ProductionRequisitionEvent, 'requisition', doc, actor, '保存备货草稿，来源需求不变，库存未扣减', after=doc.status)
    return doc


@transaction.atomic
def prepare_requisition(requisition_id, *, actor, version):
    initial = get_object(ProductionRequisition, requisition_id)
    from ..companies.scope import get_company
    get_company(initial.company_id, required=True, active=True, lock=True)
    task = get_object(ProductionTask, initial.production_task_id, lock=True)
    doc = get_object(ProductionRequisition, requisition_id, lock=True)
    require_state(doc, ('草稿', '待补领'))
    assert_version(str(doc.revision), str(version))
    validate_task(task, doc)
    totals = defaultdict(lambda: Decimal('0'))
    balances = {}
    credits = defaultdict(lambda: Decimal('0'))
    for line in doc.lines.select_related('feeding_line'):
        pending = line.prepared_quantity - line.actual_issued_quantity
        if pending:
            balance = selected_balance(doc, line, line.balance_id)
            totals[balance.pk] += pending
            balances[balance.pk] = balance
            from ..inventory.reservations.production import credit
            credits[balance.pk] += credit(line)
    if not totals:
        raise DomainError('请填写本次可实领的备货数量', code='INVALID_QUANTITY')
    for ident, quantity in totals.items():
        balance = balances[ident]
        from ..inventory.availability import available_quantity
        if quantity > available_quantity(balance) + credits[ident]:
            raise DomainError('备货批次已锁定或可用库存不足', code='INSUFFICIENT_STOCK', status_code=409)
    before = doc.status
    doc.status = '待实领'
    doc.prepared_at, doc.prepared_by = timezone.now(), actor.name
    doc.revision += 1
    doc.save()
    record_event(ProductionRequisitionEvent, 'requisition', doc, actor, '备货完成，等待实领回填；库存未扣减', before=before, after=doc.status)
    return doc


@transaction.atomic
def post_requisition(requisition_id, *, actor, key, version=None, payload=None):
    payload = payload or {}
    key = command_key(key)
    lock_command('requisition_post', key)
    initial = get_object(ProductionRequisition, requisition_id)
    from ..companies.scope import get_company
    get_company(initial.company_id, required=True, active=True, lock=True)
    task = get_object(ProductionTask, initial.production_task_id, lock=True)
    doc = get_object(ProductionRequisition, requisition_id, lock=True)
    validate_payload_company(payload, doc, required=True)
    rows = payload.get('lines', [])
    signature = hashlib.sha256(json.dumps({'id': str(doc.pk), 'actor': actor.user_id, 'receiver':payload.get('receiverName'), 'lines': sorted(rows, key=lambda row: str(row.get('id')))}, sort_keys=True, default=str).encode()).hexdigest()
    replay = ProductionRequisitionEvent.objects.filter(command_token=key).first()
    if replay:
        if replay.requisition_id != doc.pk or replay.command_signature != signature:
            raise DomainError('同一确认令牌的实领内容已变化', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
        return doc
    require_state(doc, ('待实领',))
    assert_version(str(doc.revision), str(version))
    validate_task(task, doc)
    entries = {str(line.pk): line for line in doc.lines.select_related('feeding_line__material')}
    receiver=str(payload.get('receiverName',doc.receiver_name)).strip()
    if not receiver or len(receiver)>128:raise DomainError('请填写实际领料人',code='INVALID_RECEIVER')
    doc.receiver_name=receiver
    ids = [str(row.get('id')) for row in rows]
    if len(ids) != len(set(ids)) or set(ids) != set(entries):
        raise DomainError('请逐项回填全部领料明细', code='INVALID_LINES')
    selected = []
    issued=defaultdict(lambda:Decimal('0'));reasons=defaultdict(list)
    for row in rows:
        entry=entries[str(row['id'])]
        issued[entry.feeding_line_id]+=parse_decimal(row.get('actualQuantity'))
        reasons[entry.feeding_line_id].append(str(row.get('unissuedReason','')).strip())
    for feeding_id,total in issued.items():
        remaining=Decimal(line_progress('production_feeding',feeding_id)['remaining'])
        if total>remaining:raise DomainError('合计实领超过生产剩余需求',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
        if total<remaining and not any(reasons[feeding_id]):raise DomainError('未领足需求时请填写未领原因',code='UNISSUED_REASON_REQUIRED')
    for row in rows:
        line = entries[str(row['id'])]
        quantity = parse_decimal(row.get('actualQuantity'))
        if quantity > line.prepared_quantity - line.actual_issued_quantity:
            raise DomainError('本次实领不能超过尚未实领的备货数量', code='INVALID_QUANTITY')
        reason = str(row.get('unissuedReason', '')).strip()
        if quantity > Decimal(line_progress('production_feeding', line.feeding_line_id)['remaining']):
            raise DomainError('实领超过生产剩余需求', code='SOURCE_QUANTITY_EXCEEDED', status_code=409)
        if quantity:
            selected.append((line, selected_balance(doc, line, line.balance_id), quantity))
        line.actual_issued_quantity += quantity
        line.unissued_reason = reason
        line.save()
    if not selected:
        raise DomainError('本次实领均为零，请使用“本次无货，保存待补领”',code='INVALID_QUANTITY')
    if selected:
        from ..source_documents.field_snapshots import snapshot_values
        outbound = OutboundOrder.objects.create(document_no=document_no('CK-MO'), outbound_type='生产领料', production_task=task, production_requisition=doc, task_no=task.task_no, source_display='生产领料单 ' + doc.requisition_no, source_valid=True, source_document_id=str(doc.pk), target_name=task.workshop_name, warehouse=doc.warehouse, document_date=doc.requisition_date, status='待拣货', note=doc.note, total_quantity=sum((q for _, _, q in selected), Decimal('0')), item_count=len({line.feeding_line.material_id for line, _, _ in selected}), **creator(actor), **snapshot_values(doc, OutboundOrder))
        for index, (entry, balance, quantity) in enumerate(selected, 1):
            feeding = entry.feeding_line
            OutboundOrderLine.objects.create(outbound_order=outbound, line_no=index, material=feeding.material, material_code=feeding.material_code, material_name=feeding.material_name, specification=feeding.specification, unit=feeding.unit, balance=balance, lot=balance.lot, batch_no=balance.lot.batch_no, location=balance.location, barcode=balance.lot.barcode, quantity=quantity, production_feeding_line=feeding, production_requisition_line=entry, **snapshot_values(entry, OutboundOrderLine))
        post_outbound_lines(outbound, actor=actor, key=key)
        doc.outbound_order = outbound
    before = doc.status
    doc.status = '已出库' if all(Decimal(line_progress('production_feeding',line.feeding_line_id)['remaining'])==0 for line in entries.values()) else '待补领'
    doc.revision += 1
    doc.save()
    event = record_event(ProductionRequisitionEvent, 'requisition', doc, actor, '登记本次实际领料，未领需求保留待补领', before=before, after=doc.status)
    event.command_token, event.command_signature = key, signature
    event.save(update_fields=['command_token', 'command_signature'])
    return doc


@transaction.atomic
def transition_requisition(requisition_id, action, *, actor, version):
    initial=get_object(ProductionRequisition,requisition_id)
    from ..companies.scope import get_company
    get_company(initial.company_id, required=True, active=True, lock=True)
    task=get_object(ProductionTask,initial.production_task_id,lock=True)
    doc=get_object(ProductionRequisition,requisition_id,lock=True)
    assert_version(str(doc.revision),str(version));validate_task(task,doc)
    before=doc.status
    if action=='reopen':
        require_state(doc,('待实领',));doc.status='草稿'
        text='返回备货调整，库存未变化'
    elif action=='defer':
        require_state(doc,('草稿','待补领','待实领'))
        for line in doc.lines.all():
            line.prepared_quantity=line.actual_issued_quantity
            line.unissued_reason=line.unissued_reason or '缺货，待补领'
            line.save()
        doc.status='待补领';text='本次无货，保存待补领；未生成出库单，未扣库存'
    else:raise DomainError('领料操作无效',code='INVALID_OPERATION')
    doc.revision+=1;doc.save()
    record_event(ProductionRequisitionEvent,'requisition',doc,actor,text,before=before,after=doc.status)
    return doc
