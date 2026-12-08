"""Register an existing outsourced/returned receipt without cloning its source."""
from django.db import transaction

from warehouse_management_api.master_data.models import Warehouse, WarehouseLocation
from warehouse_management_api.operations.models import InboundOrder, InboundPutawayAssignment
from ..inventory.locking import lock_command
from ..application.contracts import command_key, parse_decimal
from ..application.errors import DomainError
from .common import get_object, business_time
from .inbound_posting import verify_arrival, assign_putaway, complete_inbound


@transaction.atomic
def register_source_receipt(doc_id, payload, *, actor, key, version):
    key = command_key(key)
    lock_command("source_receipt", key)
    doc = get_object(InboundOrder, doc_id, lock=True)
    if doc.workflow_version>=2:
        raise DomainError("请从真实委外或原领料记录登记，再办理上架",code="SOURCE_DOCUMENT_REQUIRED")
    if InboundOrder.objects.filter(receipt_token=key).exclude(pk=doc.pk).exists():
        raise DomainError("重复令牌属于另一张单据", code="DUPLICATE_IDEMPOTENCY_KEY", status_code=409)
    if doc.inbound_type not in ("委外入库", "退料入库"):
        raise DomainError("仅允许办理委外或退料来源", code="SOURCE_DOCUMENT_REQUIRED")
    rows = payload.get("lines", [])
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise DomainError("需要有效来源明细", code="INVALID_LINES")
    originals = {str(line.pk): line for line in doc.lines.all()}
    ids = [str(row.get("id")) for row in rows]
    if len(ids) != len(set(ids)) or set(ids) != set(originals):
        raise DomainError("请核对全部来源物料", code="SOURCE_LINE_MISMATCH")
    expected = []
    for row in rows:
        line = originals[str(row["id"])]
        quantity = parse_decimal(row.get("actualQuantity"))
        if quantity <= 0 or quantity > line.registered_quantity:
            raise DomainError("本次数量必须为正且不超过来源登记量", code="INVALID_QUANTITY")
        location = get_object(WarehouseLocation, row.get("locationId"))
        expected.append((line.pk, quantity, str(row.get("batchNo", "")), location.pk))
    if doc.stock_posted:
        actual = sorted((line.pk, line.actual_quantity, line.batch_no, line.location_id) for line in originals.values())
        assignment = InboundPutawayAssignment.objects.filter(inbound_order=doc).first()
        if (doc.receipt_token != key or actual != sorted(expected)
            or doc.warehouse_id != get_object(Warehouse, payload.get("warehouseId")).pk
            or doc.document_date != business_time(payload.get("date")).date()
            or doc.arrival_note != str(payload.get("note", ""))
            or not assignment or assignment.assignee_name != (payload.get("assigneeName") or actor.name)
            or assignment.assigned_by_id != actor.user_id):
            raise DomainError("来源已办理，不能重复或改变办理内容", code="STOCK_ALREADY_POSTED", status_code=409)
        return doc
    verify_arrival(doc.pk, payload, actor=actor, version=version)
    doc.refresh_from_db()
    assign_putaway(doc.pk, {"assigneeName": payload.get("assigneeName") or actor.name, "lines": [
        {"id": row["id"], "locationId": row["locationId"]} for row in rows]}, actor=actor, version=doc.updated_at.isoformat())
    return complete_inbound(doc.pk, actor=actor, key=key,zero_cost_confirmed=payload.get('zeroCostConfirmed',False))
