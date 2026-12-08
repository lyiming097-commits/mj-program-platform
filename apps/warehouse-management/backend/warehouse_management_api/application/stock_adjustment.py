from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryAdjustment, InventoryAdjustmentLine, InventoryBalance, InventoryLedgerEntry
from ..inventory.locking import lock_command
from ..inventory.posting import MovementRequest,SourceRef,post_movement
from ..application.contracts import parse_decimal,command_key
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .common import business_time,creator,get_object


@transaction.atomic
def set_locked_quantity(balance_id,quantity,*,actor,key):
    key=command_key(key)
    desired=parse_decimal(quantity)
    lock_command("stock_lock",key)
    balance=get_object(InventoryBalance,balance_id,lock=True)
    ledger_key="lock:"+str(key)
    existing=InventoryLedgerEntry.objects.filter(idempotency_key=ledger_key).first()
    if existing:
        if existing.balance_id!=int(balance_id) or existing.locked_after!=desired or existing.effective_user_id!=actor.user_id:
            raise DomainError("重复令牌与锁定输入不一致",code="DUPLICATE_IDEMPOTENCY_KEY",status_code=409)
        return balance
    if desired>balance.on_hand_quantity-balance.business_reserved_quantity:
        raise DomainError("人工锁定与业务预留合计超过现有库存，请先核对采购备料依据",code="STOCK_RESERVED",status_code=409)
    delta=desired-balance.locked_quantity
    if delta:
        post_movement(MovementRequest(balance.pk,"adjustment",Decimal("0"),delta,"inventory_balance",str(balance.pk),None,actor,ledger_key,timezone.now(),balance.lot.unit_cost,reason="库存锁定" if delta>0 else "库存解锁"))
        balance.refresh_from_db()
        if balance.status not in ("已封存","待处理"):
            balance.status="已锁定" if desired==balance.on_hand_quantity and desired>0 else "正常"
            balance.save(update_fields=["status","updated_at"])
    return balance


@transaction.atomic
def adjust_stock(payload,*,actor,key):
    key=command_key(key)
    delta=parse_decimal(payload.get("quantityDelta"),signed=True)
    reason=str(payload.get("reason","")).strip()
    if not delta or not reason:
        raise DomainError("调整必须包含非零数量和原因",code="INVALID_ADJUSTMENT")
    lock_command("adjustment",key)
    balance=get_object(InventoryBalance,payload.get("balanceId"),lock=True)
    company=validate_payload_company(payload,balance,required=True)
    number="TZ-"+str(key)
    when=business_time(payload.get("date"))
    existing=InventoryAdjustment.objects.filter(document_no=number).first()
    if existing:
        line=existing.lines.get()
        if existing.created_by_id!=actor.user_id or line.balance_id!=int(payload.get("balanceId")) or line.quantity_delta!=delta or existing.reason!=reason or existing.adjustment_date!=when.date():
            raise DomainError("重复令牌与调整输入不一致",code="DUPLICATE_IDEMPOTENCY_KEY",status_code=409)
        from .inventory_costs import validate_confirmation_replay
        validate_confirmation_replay(InventoryLedgerEntry.objects.filter(adjustment_line=line),payload.get("zeroCostConfirmed",False))
        return existing
    after=balance.on_hand_quantity+delta
    if after<balance.locked_quantity+balance.business_reserved_quantity or after<0:
        raise DomainError("调整后库存不能低于人工锁定与业务预留，请先核对采购备料依据",code="STOCK_RESERVED",status_code=409)
    adjustment=InventoryAdjustment.objects.create(company=company,document_no=number,adjustment_date=when.date(),reason=reason,status="草稿",**creator(actor))
    line=InventoryAdjustmentLine.objects.create(adjustment=adjustment,line_no=1,balance=balance,material=balance.material,lot=balance.lot,warehouse=balance.warehouse,location=balance.location,quantity_delta=delta,quantity_before=balance.on_hand_quantity,quantity_after=after,locked_before=balance.locked_quantity,locked_after=balance.locked_quantity,unit_cost=balance.lot.unit_cost)
    post_movement(MovementRequest(balance.pk,"adjustment",delta,Decimal("0"),"inventory_adjustment",number,SourceRef("adjustment_line_id",line.pk),actor,"adjustment:"+str(key),when,balance.lot.unit_cost,when.year,when.month,reason,zero_cost_confirmed=payload.get('zeroCostConfirmed',False)))
    adjustment.status="已记账"
    adjustment.posted_at=timezone.now()
    adjustment.save(update_fields=["status","posted_at","updated_at"])
    return adjustment
