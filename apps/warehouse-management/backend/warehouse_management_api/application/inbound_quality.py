"""Receipt quality is separate from stock posting; a batch commits as one unit."""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from warehouse_management_api.operations.models import InboundOrder, InboundOrderEvent, InboundPutawayAssignment
from .common import get_object, check_version, require_state, record_event
from .contracts import parse_decimal, command_key, signature
from .errors import DomainError, command_context
from ..companies.scope import validate_payload_company
from ..inventory.locking import lock_command


@transaction.atomic
def inspect_receipt(doc_id, payload, *, actor, pending_only=False):
    key = command_key(payload['key']) if payload.get('key') else None
    if key:
        lock_command('inbound_command', key)
    doc=get_object(InboundOrder,doc_id,lock=True)
    validate_payload_company(payload,doc,required=True)
    fingerprint = signature({'id':str(doc.pk),'companyId':str(doc.company_id),'actor':actor.user_id,
                             'version':payload.get('version'),'lines':payload.get('lines'),'note':payload.get('note','')})
    if key:
        from .inbound_commands import command_event
        if command_event(key, fingerprint, 'quality'):
            return doc
    from .source_receiving import validate_receiving_source
    validate_receiving_source(doc)
    if not doc.purchase_order_id or doc.workflow_version < 2:
        raise DomainError("仅新流程采购收货需要质检",code="INVALID_OPERATION")
    if doc.stock_posted or doc.purchase_returns.exists():
        raise DomainError("已记账或已生成退货依据，不能改写质检",code="QUALITY_IMMUTABLE",status_code=409)
    require_state(doc,("待质检","待上架","待退货"))
    check_version(doc,payload.get("version"))
    if pending_only and doc.quality_checked:
        raise DomainError('已经质检，请从单据详情修改',code='QUALITY_ALREADY_CHECKED',status_code=409)
    rows=payload.get("lines",[])
    lines={str(line.pk):line for line in doc.lines.all()}
    ids=[str(row.get("id")) for row in rows]
    if len(ids)!=len(set(ids)) or set(ids)!=set(lines):
        raise DomainError("请逐项核对全部收货明细",code="INVALID_LINES")
    for row in rows:
        line=lines[str(row["id"])]
        with command_context(f'物料 {line.material_code or line.material.code} {line.material_name or line.material.name}'):
            _inspect_line(line, row, pending_only=pending_only)
    before=doc.status
    doc.quality_checked=True
    doc.quality_checked_by=actor.name
    doc.quality_checked_at=timezone.now()
    doc.quality_note=str(payload.get("note",""))
    doc.total_quantity=sum((line.actual_quantity for line in lines.values()),Decimal("0"))
    doc.status="待上架" if any(line.accepted_quantity>0 for line in lines.values()) else "待退货"
    InboundPutawayAssignment.objects.filter(inbound_order=doc).delete()
    doc.save()
    event=record_event(InboundOrderEvent,"inbound_order",doc,actor,"完成逐项质检；合格品待上架，不合格品待退货，尚未记账",before=before,after=doc.status,event_type="quality")
    if key:
        event.command_token=key
        event.command_signature=fingerprint
        event.save(update_fields=['command_token','command_signature'])
    return doc


def _inspect_line(line, row, *, pending_only):
    actual=parse_decimal(row.get("actualQuantity"))
    accepted=parse_decimal(row.get("acceptedQuantity"))
    rejected=parse_decimal(row.get("rejectedQuantity"))
    if pending_only and actual != line.actual_quantity:
        raise DomainError('批量质检不能修改实收数量，请从单笔收货核验办理',code='INVALID_QUALITY_QUANTITY')
    if actual>line.registered_quantity or accepted+rejected!=actual:
        raise DomainError("合格与不合格数量之和必须等于实收，实收不能超过登记量",code="INVALID_QUALITY_QUANTITY")
    if rejected > 0 and not str(row.get('note', '')).strip():
        raise DomainError('有不合格品时请填写逐项不合格原因',code='QUALITY_REASON_REQUIRED')
    line.actual_quantity=actual
    line.accepted_quantity=accepted
    line.rejected_quantity=rejected
    line.quality_note=str(row.get("note", ""))
    line.save()


@transaction.atomic
def inspect_receipts(payload, *, actor):
    from .batch_inbound.common import batch_rows, run_batch
    rows=batch_rows(payload,'receipts',id_field='id')
    ids=[str(row.get("id")) for row in rows]
    if not rows or len(rows)>200 or len(ids)!=len(set(ids)):
        raise DomainError("批量质检需要不重复的收货记录",code="INVALID_LINES")
    tokens=[row.get('key') for row in rows if row.get('key')]
    if len(tokens)!=len(set(tokens)):
        raise DomainError('各收货单必须使用独立质检令牌',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
    def execute():
        documents = []
        for row in sorted(rows, key=lambda row:str(row['id'])):
            doc = get_object(InboundOrder, row['id'])
            with command_context(f'收货单 {doc.document_no}'):
                documents.append(inspect_receipt(row['id'], {**row, 'companyId':payload.get('companyId')}, actor=actor, pending_only=True))
        return documents
    return run_batch(payload,'quality',actor=actor,execute=execute)
