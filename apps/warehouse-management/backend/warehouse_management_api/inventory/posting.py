from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryBalance, InventoryLedgerEntry
from ..application.actor import Actor
from ..application.contracts import parse_decimal
from ..application.errors import DomainError
from .locking import lock_command


@dataclass(frozen=True)
class SourceRef:
    field: str
    line_id: int


@dataclass(frozen=True)
class MovementRequest:
    balance_id: int
    movement_type: str
    quantity_delta: Decimal
    locked_quantity_delta: Decimal
    source_document_type: str
    source_document_no: str
    source: SourceRef | None
    actor: Actor
    idempotency_key: str
    occurred_at: datetime
    unit_cost: Decimal
    fiscal_year: int | None = None
    fiscal_period: int | None = None
    reason: str = ""
    zero_cost_confirmed: bool = False


SOURCES = {
    "inbound_order_line_id": ("inbound_order", "document_no", "inbound", {"inbound"}),
    "outbound_order_line_id": ("outbound_order", "document_no", "outbound", {"outbound"}),
    "transfer_order_line_id": ("transfer_order", "document_no", "transfer", {"transfer_out", "transfer_in"}),
    "adjustment_line_id": ("adjustment", "document_no", "inventory_adjustment", {"adjustment"}),
    "count_line_id": ("inventory_count", "document_no", "inventory_count", {"count"}),
    "initial_import_row_id": ("import_job", "id", "initial_stock_import", {"initial"}),
}


def validate_replay(entry, request):
    # Historical successes predate acknowledgement; replay remains read-only.
    if entry.zero_cost_confirmed and request.zero_cost_confirmed is not True:
        raise DomainError("同一操作令牌的零成本确认已改变", code="DUPLICATE_IDEMPOTENCY_KEY", status_code=409)
    values = {"balance_id":request.balance_id, "movement_type":request.movement_type,
              "quantity_delta":request.quantity_delta,"locked_quantity_delta":request.locked_quantity_delta,
              "source_document_type":request.source_document_type,"source_document_no":request.source_document_no,
              "unit_cost":request.unit_cost,"fiscal_year":request.fiscal_year,"fiscal_period":request.fiscal_period,
              "effective_user_id":request.actor.user_id,"reason":request.reason}
    if request.source:
        values[request.source.field] = request.source.line_id
    if any(getattr(entry,k) != v for k,v in values.items()) or timezone.localdate(entry.occurred_at) != timezone.localdate(request.occurred_at):
        raise DomainError("同一操作令牌的业务输入已改变", code="DUPLICATE_IDEMPOTENCY_KEY", status_code=409)
    return entry


def validate_source(balance, request):
    if balance.lot.material_id != balance.material_id or balance.location.warehouse_id != balance.warehouse_id:
        raise DomainError("库存维度不一致", code="INVENTORY_DIMENSION_MISMATCH")
    if request.source is None:
        if request.quantity_delta != 0 or request.movement_type != "adjustment" or request.source_document_type != "inventory_balance" or request.source_document_no != str(balance.pk):
            raise DomainError("数量变动必须引用一个业务来源明细", code="SOURCE_LINE_MISMATCH")
        return
    config = SOURCES.get(request.source.field)
    if config is None:
        raise DomainError("来源关联类型错误", code="SOURCE_LINE_MISMATCH")
    parent_attr, number_attr, source_type, movement_types = config
    field = InventoryLedgerEntry._meta.get_field(request.source.field.removesuffix("_id"))
    line = field.remote_field.model.objects.select_related(parent_attr).filter(pk=request.source.line_id).first()
    if line is None or request.movement_type not in movement_types or request.source_document_type != source_type:
        raise DomainError("来源行或库存方向错误", code="SOURCE_LINE_MISMATCH")
    parent = getattr(line, parent_attr)
    if str(getattr(parent,number_attr)) != request.source_document_no:
        raise DomainError("来源单号不一致", code="SOURCE_LINE_MISMATCH")
    material_id, lot_id = getattr(line,"material_id",None), getattr(line,"lot_id",None)
    warehouse_id, location_id = getattr(parent,"warehouse_id",None), getattr(line,"location_id",None)
    if request.source.field=='outbound_order_line_id' and getattr(parent,'sales_delivery_push_id',None):
        warehouse_id=line.balance.warehouse_id
    if request.source.field == "adjustment_line_id":
        warehouse_id = line.warehouse_id
        if line.quantity_delta != request.quantity_delta:
            raise DomainError("调整来源数量不一致", code="SOURCE_LINE_MISMATCH")
    if request.source.field == "outbound_order_line_id" and (line.balance_id != balance.pk or request.quantity_delta != -line.quantity):
        raise DomainError("出库来源数量或库存不一致", code="SOURCE_LINE_MISMATCH")
    if request.source.field == "inbound_order_line_id":
        from ..application.inbound_posting import posting_quantity
        if request.quantity_delta != posting_quantity(line):
            raise DomainError("入库合格数量不一致", code="SOURCE_LINE_MISMATCH")
    if request.source.field == "transfer_order_line_id":
        incoming = request.movement_type == "transfer_in"
        material_id = line.to_material_id if incoming else line.material_id
        lot_id = line.to_lot_id if incoming else line.lot_id
        warehouse_id = parent.to_warehouse_id if incoming else parent.from_warehouse_id
        location_id = line.to_location_id if incoming else line.from_location_id
        if request.quantity_delta != (line.quantity if incoming else -line.quantity) or (not incoming and line.source_balance_id != balance.pk):
            raise DomainError("调拨来源数量或余额不一致", code="SOURCE_LINE_MISMATCH")
    if any(a != b for a,b in ((material_id,balance.material_id),(lot_id,balance.lot_id),(warehouse_id,balance.warehouse_id),(location_id,balance.location_id))):
        raise DomainError("来源物料、批次、仓库或库位不一致", code="SOURCE_LINE_MISMATCH")
    if request.movement_type in ("inbound","transfer_in") and request.quantity_delta <= 0:
        raise DomainError("入库数量方向错误",code="INVALID_QUANTITY")
    if request.movement_type in ("outbound","transfer_out") and request.quantity_delta >= 0:
        raise DomainError("出库数量方向错误",code="INVALID_QUANTITY")
    return line, parent


@transaction.atomic
def post_movement(request):
    quantity = parse_decimal(request.quantity_delta, signed=True)
    locked_delta = parse_decimal(request.locked_quantity_delta, signed=True)
    from ..application.inventory_costs import inventory_cost, confirmation_flag, require_zero_cost_confirmation
    cost = inventory_cost(request.unit_cost)
    confirmed = confirmation_flag(request.zero_cost_confirmed)
    if not request.actor.user_id or not request.idempotency_key or len(request.idempotency_key) > 128:
        raise DomainError("缺少有效的操作者或操作令牌",code="INVALID_OPERATION")
    if quantity == 0 and locked_delta == 0:
        raise DomainError("库存变动不能为空", code="EMPTY_MOVEMENT")
    if (request.fiscal_year is None) != (request.fiscal_period is None) or (request.fiscal_year is not None and (request.fiscal_year <= 0 or request.fiscal_period <= 0)):
        raise DomainError("会计年度和期间必须成对有效",code="INVALID_PERIOD")
    lock_command("ledger",request.idempotency_key)
    from ..application.common import get_object
    from ..companies.scope import validate_ownership
    balance = get_object(InventoryBalance, request.balance_id, lock=True)
    validate_ownership(balance)
    existing = InventoryLedgerEntry.objects.filter(idempotency_key=request.idempotency_key).first()
    if existing is not None:
        return validate_replay(existing,request)
    from ..master_data.catalog_sync.readiness import require_usable
    require_usable(balance.material)
    if cost != balance.lot.unit_cost:
        raise DomainError("记账成本必须沿用批次成本", code="LOT_COST_MISMATCH")
    if quantity > 0:
        require_zero_cost_confirmation([{'companyId': str(balance.warehouse.company_id),
            'documentNo': request.source_document_no, 'materialId': str(balance.material_id),
            'materialName': balance.material.name, 'batchNo': balance.lot.batch_no,
            'quantity': str(quantity), 'unitCost': str(cost)}], confirmed)
    new_quantity = balance.on_hand_quantity + quantity
    new_locked = balance.locked_quantity + locked_delta
    if new_quantity < 0 or new_locked < 0 or new_locked > new_quantity:
        raise DomainError("可用库存不足或锁定量超限",code="INSUFFICIENT_STOCK",status_code=409)
    if quantity < 0 and (balance.status in ("已封存","已锁定","待处理") or balance.warehouse.status != "在用" or balance.material.status != "启用" or balance.location.status not in ("在用","预警")):
        raise DomainError("该库存当前不可出库",code="STOCK_UNAVAILABLE",status_code=409)
    receiving_isolation = request.movement_type == "transfer_in" and balance.warehouse.warehouse_type in ("封存库", "隔离库")
    allowed_locations = ("在用", "预警", "锁定") if receiving_isolation else ("在用", "预警")
    if quantity > 0 and (balance.warehouse.status != "在用" or balance.material.status != "启用" or balance.location.status not in allowed_locations):
        raise DomainError("仓库、物料或库位不可用于当前作业", code="RESOURCE_INACTIVE", status_code=409)
    source_record = validate_source(balance,request)
    from .reservations.readiness import own_credit, consume
    source_line = source_record[0] if source_record else None
    credit = min(-quantity, own_credit(source_line)) if quantity < 0 and source_line is not None else Decimal('0')
    remaining_reserved = balance.business_reserved_quantity - credit
    if new_quantity < new_locked + remaining_reserved:
        from .reservations.models import StockReservationAllocation
        tasks = StockReservationAllocation.objects.filter(balance=balance, held_quantity__gt=0).values_list('reservation__task_number', flat=True).distinct()
        raise DomainError('库存不能低于人工锁定与业务预留；预留依据：' + '、'.join(tasks),
            code='STOCK_RESERVED', status_code=409)
    if quantity < 0 and source_line is not None:
        consumed = consume(balance, source_line, -quantity, request.actor)
        balance.business_reserved_quantity -= consumed
    balance.on_hand_quantity, balance.locked_quantity = new_quantity,new_locked
    balance.row_version += 1
    if quantity != 0:
        balance.last_movement_at = request.occurred_at
        if balance.status in ("正常","低于安全线"):
            balance.status = "正常"
    balance.save(update_fields=["on_hand_quantity","locked_quantity","business_reserved_quantity","row_version","last_movement_at","status","updated_at"])
    source = {request.source.field:request.source.line_id} if request.source else {}
    return InventoryLedgerEntry.objects.create(
        balance=balance, material_id=balance.material_id, lot_id=balance.lot_id,
        warehouse_id=balance.warehouse_id, location_id=balance.location_id,
        movement_type=request.movement_type,quantity_delta=quantity,locked_quantity_delta=locked_delta,
        on_hand_after=new_quantity,locked_after=new_locked,unit_cost=cost,
        zero_cost_confirmed=quantity > 0 and cost == 0 and confirmed,
        source_document_type=request.source_document_type,source_document_no=request.source_document_no,
        fiscal_year=request.fiscal_year,fiscal_period=request.fiscal_period,
        planning_tracking_no=(getattr(source_record[0], 'planning_tracking_no', '') or None) if source_record else None,
        source_transaction_type=(getattr(source_record[1], 'document_category', '') or getattr(source_record[1], 'inbound_type', '') or getattr(source_record[1], 'outbound_type', '') or getattr(source_record[1], 'transfer_type', '') or None) if source_record else None,
        occurred_at=request.occurred_at,idempotency_key=request.idempotency_key,reason=request.reason,
        **request.actor.audit_fields(),**source,
    )
