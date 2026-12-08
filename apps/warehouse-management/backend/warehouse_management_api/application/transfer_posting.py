from decimal import Decimal
from django.db import transaction

from warehouse_management_api.inventory.models import InventoryBalance
from warehouse_management_api.master_data.models import Material, Warehouse, WarehouseLocation
from warehouse_management_api.operations.models import TransferOrder, TransferOrderEvent, TransferOrderLine
from ..inventory.balances import ensure_balance
from ..inventory.locking import lock_command
from ..inventory.posting import MovementRequest,SourceRef,post_movement
from ..application.contracts import parse_decimal,command_key,document_no
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .common import business_time,creator,get_object,require_state,require_active,record_event,check_version
from .creation_commands import idempotent_creation
from ..operations.transfer_scope import UNSPECIFIED, lock_companies, transfer_scope, validate_transfer_ownership
from ..inventory.reservations.readiness import require_ready, spendable


def locked_transfer(ident, company_id, action):
    initial = get_object(TransferOrder, ident)
    transfer_scope(initial, company_id, action)
    return get_object(TransferOrder, ident, lock=True)


@transaction.atomic
def transition_transfer(transfer_id,action,*,actor,key,version,company_id=UNSPECIFIED):
    steps={
        'approve':('待审核','待备货','approval_token','仓库审核通过，待备货，库存未变化'),
        'prepare':('待备货','待发出','preparation_token','备货完成，待确认发出，库存未变化'),
        'arrive':('运输中','待接收确认','arrival_token','登记已到达，待接收确认，库存未变化'),
    }
    if action not in steps:raise DomainError('调拨操作无效',code='INVALID_OPERATION')
    before,after,field,text=steps[action]
    key=command_key(key);lock_command('transfer_'+action,key)
    doc=locked_transfer(transfer_id,company_id,action)
    if TransferOrder.objects.filter(**{field:key}).exclude(pk=doc.pk).exists():raise DomainError('令牌属于其他调拨单',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
    if getattr(doc,field)==key:return doc
    require_state(doc,(before,));check_version(doc,version)
    require_ready(doc)
    for line in doc.lines.all():_transfer_line_valid(doc,line,dispatch=action!='arrive')
    setattr(doc,field,key);doc.status=after;doc.save()
    record_event(TransferOrderEvent,'transfer_order',doc,actor,text,before=before,after=after)
    return doc


def _transfer_line_valid(doc,line,*,dispatch):
    validate_transfer_ownership(line)
    source=get_object(InventoryBalance,line.source_balance_id)
    if source.warehouse_id!=doc.from_warehouse_id or source.material_id!=line.material_id or source.lot_id!=line.lot_id or source.location_id!=line.from_location_id:
        raise DomainError("调拨来源库存维度已变化",code="SOURCE_LINE_MISMATCH")
    require_active(doc.to_warehouse,line.to_material,line.to_location,allow_locked=doc.to_warehouse.warehouse_type in ("封存库","隔离库"))
    if dispatch:
        require_active(doc.from_warehouse,line.material,line.from_location)
        if line.quantity>spendable(source,line):
            raise DomainError("调拨来源可用库存不足",code="INSUFFICIENT_STOCK",status_code=409)
    return source


@transaction.atomic
@idempotent_creation('transfer_order')
def create_transfer(payload,*,actor):
    origin=get_object(Warehouse,payload.get("fromWarehouseId"))
    target=get_object(Warehouse,payload.get("toWarehouseId"))
    lock_companies((origin.company_id,target.company_id))
    validate_payload_company(payload,origin,required=True)
    cross_company=origin.company_id!=target.company_id
    if cross_company and not payload.get('toCompanyId'):
        raise DomainError('跨公司调拨必须选择调入公司',code='COMPANY_MISMATCH')
    if payload.get('toCompanyId') and str(payload['toCompanyId'])!=str(target.company_id):
        raise DomainError('目标仓库不属于所选调入公司',code='COMPANY_MISMATCH')
    if origin.pk==target.pk:raise DomainError("调出与调入仓库必须不同",code="INVALID_WAREHOUSE")
    rows=payload.get("lines")
    if not isinstance(rows,list) or not rows or len(rows)>2000:raise DomainError("调拨至少需要一项物料",code="INVALID_LINES")
    when=business_time(payload.get("date"))
    doc=TransferOrder.objects.create(document_no=document_no("DB"),transfer_type=str(payload.get("transferType","仓间调拨")),from_warehouse=origin,to_warehouse=target,planned_date=when.date(),status="待审核",note=str(payload.get("note","")),is_batch_transfer=True,**creator(actor,payload))
    seen=set()
    total=Decimal("0")
    for index,row in enumerate(rows,1):
        source=get_object(InventoryBalance,row.get("sourceBalanceId",row.get("balanceId")))
        if source.pk in seen:raise DomainError("同一来源库存不能重复选择",code="INVALID_LINES")
        seen.add(source.pk)
        quantity=parse_decimal(row.get("quantity"))
        if quantity<=0:raise DomainError("调拨数量必须大于零",code="INVALID_QUANTITY")
        location=get_object(WarehouseLocation,row.get("toLocationId"))
        if row.get('toMaterialId') not in (None, '', source.material_id, str(source.material_id)):
            raise DomainError(f'第 {index} 行：调入物料必须沿用来源的全局物料档案',code='TRANSFER_MATERIAL_MISMATCH')
        material=get_object(Material,source.material_id)
        line=TransferOrderLine.objects.create(transfer_order=doc,line_no=index,source_balance=source,material=source.material,material_code=source.material.code,material_name=source.material.name,specification=source.material.specification,category=source.material.category,unit=source.material.unit,lot=source.lot,batch_no=source.lot.batch_no,from_location=source.location,to_location=location,quantity=quantity,source_unit_cost=source.lot.unit_cost,
            to_material=material,to_material_code=material.code,to_material_name=material.name,to_specification=material.specification,to_unit=material.unit,to_lot=None if cross_company else source.lot)
        from .document_descriptions import description_values
        for name, value in description_values(row, TransferOrderLine, line=True).items():
            setattr(line, name, value)
        line.save()
        _transfer_line_valid(doc,line,dispatch=True)
        total+=quantity
    doc.total_quantity=total
    doc.item_count=len(seen)
    doc.save(update_fields=["total_quantity","item_count","updated_at"])
    from .document_descriptions import save_descriptions
    save_descriptions(doc, payload)
    record_event(TransferOrderEvent,"transfer_order",doc,actor,"创建全单双阶段调拨",after=doc.status)
    return doc


@transaction.atomic
def dispatch_transfer(transfer_id,*,actor,key,version=None,company_id=UNSPECIFIED):
    key=command_key(key)
    lock_command("transfer_dispatch",key)
    doc=locked_transfer(transfer_id,company_id,'dispatch')
    if TransferOrder.objects.filter(dispatch_token=key).exclude(pk=doc.pk).exists():raise DomainError('令牌属于其他调拨单',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
    if doc.dispatched:
        if doc.workflow_version>=2 and doc.dispatch_token!=key:raise DomainError('调拨已发出',code='ALREADY_SUBMITTED',status_code=409)
        return doc
    require_state(doc,("待发出",) if doc.workflow_version>=2 else ("待审核",))
    if doc.workflow_version>=2:check_version(doc,version)
    require_ready(doc)
    lines=list(doc.lines.select_related("material","lot","from_location","to_location").order_by("source_balance_id","pk"))
    list(InventoryBalance.objects.select_for_update(of=("self",)).filter(pk__in=[line.source_balance_id for line in lines]).order_by("pk"))
    when=business_time(doc.planned_date)
    for line in lines:
        source=_transfer_line_valid(doc,line,dispatch=True)
        post_movement(MovementRequest(source.pk,"transfer_out",-line.quantity,Decimal("0"),"transfer",doc.document_no,SourceRef("transfer_order_line_id",line.pk),actor,f"transfer:{doc.pk}:out:{line.pk}",when,line.lot.unit_cost,when.year,when.month,doc.note))
    before=doc.status
    doc.dispatched=True
    doc.dispatch_token=key
    doc.status="运输中"
    doc.save(update_fields=["dispatched","dispatch_token","status","updated_at"])
    record_event(TransferOrderEvent,"transfer_order",doc,actor,"全部明细从调出仓发出，等待接收",before=before,after=doc.status)
    return doc


@transaction.atomic
def receive_transfer(transfer_id,*,actor,key,version=None,company_id=UNSPECIFIED,zero_cost_confirmed=False):
    key=command_key(key)
    lock_command("transfer_receive",key)
    doc=locked_transfer(transfer_id,company_id,'receive')
    if TransferOrder.objects.filter(receive_token=key).exclude(pk=doc.pk).exists():raise DomainError('令牌属于其他调拨单',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
    if doc.received:
        if doc.workflow_version>=2 and doc.receive_token!=key:raise DomainError('调拨已接收',code='ALREADY_SUBMITTED',status_code=409)
        from .inventory_costs import validate_confirmation_replay
        from ..inventory.models import InventoryLedgerEntry
        validate_confirmation_replay(InventoryLedgerEntry.objects.filter(transfer_order_line__transfer_order=doc,movement_type="transfer_in"),zero_cost_confirmed)
        return doc
    require_state(doc,("待接收确认",) if doc.workflow_version>=2 else ("运输中",))
    if doc.workflow_version>=2:check_version(doc,version)
    require_ready(doc)
    if not doc.dispatched:raise DomainError("调拨尚未发出",code="INVALID_STATE")
    from .inventory_costs import require_zero_cost_confirmation, cost_line
    require_zero_cost_confirmation([{**cost_line(doc,line,line.quantity),
        'companyId':str(doc.to_warehouse.company_id), 'companyName':doc.to_warehouse.company.name}
        for line in doc.lines.all()],zero_cost_confirmed)
    when=business_time(doc.planned_date)
    for line in doc.lines.select_related("material","lot","to_material","to_lot","from_location","to_location").order_by("to_material_id","lot_id","to_location_id","pk"):
        _transfer_line_valid(doc,line,dispatch=False)
        from .transfer_receiving import receiving_lot
        lot=receiving_lot(line)
        target=ensure_balance(material_id=line.to_material_id,lot_id=lot.pk,warehouse_id=doc.to_warehouse_id,location_id=line.to_location_id)
        post_movement(MovementRequest(target.pk,"transfer_in",line.quantity,Decimal("0"),"transfer",doc.document_no,SourceRef("transfer_order_line_id",line.pk),actor,f"transfer:{doc.pk}:in:{line.pk}",when,lot.unit_cost,when.year,when.month,doc.note,zero_cost_confirmed=zero_cost_confirmed))
        if doc.to_warehouse.warehouse_type in ("封存库","待处理库"):
            target.status="已封存" if doc.to_warehouse.warehouse_type=="封存库" else "待处理"
            target.save(update_fields=["status","updated_at"])
        from ..inventory.reservations.receiving import reserve_received
        reserve_received(line, target, actor)
    before=doc.status
    doc.received=True
    doc.receive_token=key
    doc.status="已完成"
    doc.save(update_fields=["received","receive_token","status","updated_at"])
    record_event(TransferOrderEvent,"transfer_order",doc,actor,"全部明细按批次、库位接收入库",before=before,after=doc.status)
    return doc
