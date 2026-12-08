from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryLot
from warehouse_management_api.master_data.models import Material, Warehouse, WarehouseLocation
from warehouse_management_api.operations.models import InboundOrder, InboundOrderEvent, InboundOrderLine, InboundPutawayAssignment
from ..inventory.balances import ensure_balance
from ..inventory.locking import lock_command
from ..inventory.posting import MovementRequest,SourceRef,post_movement
from ..application.contracts import parse_decimal,command_key,document_no,signature
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .common import business_time,creator,get_object,require_state,check_version,require_active,record_event
from .creation_commands import idempotent_creation
from .inbound_commands import inbound_command, run_inbound_command
from .document_descriptions import description_values, save_descriptions
from .inventory_costs import inventory_cost, require_zero_cost_confirmation, cost_line


def inbound_signature(doc):
    if doc.workflow_version<2:
        return signature([doc.warehouse_id,[[line.pk,line.material_id,str(line.actual_quantity),line.lot_id,line.batch_no,line.location_id] for line in doc.lines.order_by("pk")]])
    return signature([doc.warehouse_id,[[line.pk,line.material_id,str(line.actual_quantity),str(line.accepted_quantity),str(line.rejected_quantity),line.lot_id,line.batch_no,line.location_id] for line in doc.lines.order_by("pk")]])


def _lot(company,material,batch,day,cost):
    lock_command("lot",f"{company.pk}:{material.pk}:{batch}")
    lot,_=InventoryLot.objects.get_or_create(company=company,material=material,batch_no=batch,
        defaults={"received_date":day,"unit_cost":cost,"barcode":f"LOT-{company.code}-{material.code}-{batch}"})
    if lot.unit_cost!=cost:raise DomainError("批次单位成本不一致",code="LOT_COST_MISMATCH")
    return lot


@transaction.atomic
@idempotent_creation('inbound_order')
def create_inbound(payload,*,actor):
    kind=payload.get("inboundType","其他入库")
    if kind=="退料入库":
        from .production_returns import create_production_return
        return create_production_return(payload,actor=actor)
    if kind!="其他入库":
        raise DomainError("采购、生产和委外入库请从真实来源单据办理",code="SOURCE_DOCUMENT_REQUIRED")
    warehouse=get_object(Warehouse,payload.get("warehouseId"))
    validate_payload_company(payload,warehouse,required=True)
    when=business_time(payload.get("date"))
    rows=payload.get("lines")
    if not isinstance(rows,list) or not rows or len(rows)>2000:raise DomainError("入库单需要有效明细",code="INVALID_LINES")
    doc=InboundOrder.objects.create(document_no=document_no("RK"),inbound_type=kind,warehouse=warehouse,document_date=when.date(),status="草稿",manual_receipt=True,source_display=str(payload.get("sourceDisplay","")),source_document_id=str(payload.get("sourceDocumentId","")),party_name=str(payload.get("partyName","")),note=str(payload.get("note","")),**creator(actor,payload))
    quantities=[]
    for index,row in enumerate(rows,1):
        material=get_object(Material,row.get("materialId"))
        require_active(warehouse,material)
        quantity=parse_decimal(row.get("registeredQuantity",row.get("quantity")))
        if quantity<=0:raise DomainError("登记数量必须大于零",code="INVALID_QUANTITY")
        if row.get("unit",material.unit)!=material.unit:raise DomainError("暂不支持单位换算",code="UNIT_CONVERSION_UNSUPPORTED")
        batch=str(row.get("batchNo") or f"RK-{when:%Y%m%d}-{uuid4().hex[:12].upper()}").strip()
        if not batch or len(batch)>128:raise DomainError("批次编号无效",code="INVALID_BATCH")
        cost=inventory_cost(row.get("unitCost"), label=f'第 {index} 行库存单位成本')
        lot=_lot(doc.company,material,batch,when.date(),cost)
        InboundOrderLine.objects.create(inbound_order=doc,line_no=index,material=material,material_code=material.code,material_name=material.name,specification=material.specification,unit=material.unit,lot=lot,batch_no=batch,barcode=lot.barcode,registered_quantity=quantity,actual_quantity=quantity, **description_values(row, InboundOrderLine, line=True))
        if row.get("locationId"):
            location=get_object(WarehouseLocation,row["locationId"])
            require_active(warehouse,material,location)
            InboundOrderLine.objects.filter(inbound_order=doc,line_no=index).update(location=location)
        quantities.append(quantity)
    doc.total_quantity=sum(quantities,Decimal("0"))
    doc.item_count=doc.lines.values("material_id").distinct().count()
    doc.save(update_fields=["total_quantity","item_count","updated_at"])
    save_descriptions(doc, payload)
    require_zero_cost_confirmation([cost_line(doc, line, line.registered_quantity) for line in doc.lines.all()], payload.get('zeroCostConfirmed', False))
    record_event(InboundOrderEvent,"inbound_order",doc,actor,"创建入库登记草稿",after="草稿")
    if any(line.lot.unit_cost == 0 for line in doc.lines.all()):
        record_event(InboundOrderEvent,"inbound_order",doc,actor,"已确认按零成本登记（库存未增加）",after=doc.status)
    return doc


@transaction.atomic
@inbound_command('verify-arrival')
def verify_arrival(doc_id,payload,*,actor,version):
    doc=get_object(InboundOrder,doc_id,lock=True)
    validate_payload_company(payload,doc)
    from .source_receiving import validate_receiving_source
    validate_receiving_source(doc)
    require_state(doc,("草稿","待上架"))
    check_version(doc,version)
    if doc.stock_posted:raise DomainError("单据已入库",code="STOCK_ALREADY_POSTED",status_code=409)
    if doc.workflow_version >= 2 and doc.purchase_order_id:
        raise DomainError("采购到货请通过质检办理，不能跳过质检",code="QUALITY_REQUIRED")
    if payload.get("warehouseId"):
        warehouse=get_object(Warehouse,payload["warehouseId"])
        for line in doc.lines.all():
            require_active(warehouse,line.material)
        doc.warehouse=warehouse
        validate_receiving_source(doc)
    if payload.get("date"):
        doc.document_date=business_time(payload["date"]).date()
    entries=payload.get("lines",[])
    lines={str(line.pk):line for line in doc.lines.all()}
    ids=[str(row.get("id")) for row in entries]
    if len(ids)!=len(set(ids)) or set(ids)!=set(lines):raise DomainError("到货明细与单据不一致",code="SOURCE_LINE_MISMATCH")
    for entry in entries:
        line=lines[str(entry["id"])]
        line.actual_quantity=parse_decimal(entry.get("actualQuantity"))
        if line.actual_quantity<0 or (doc.inbound_type!="其他入库" and line.actual_quantity>line.registered_quantity):
            raise DomainError("实收数量不能为负或超过登记数量",code="INVALID_QUANTITY")
        if "batchNo" in entry:
            batch=str(entry["batchNo"]).strip()
            if not batch or len(batch)>128:raise DomainError("批次编号无效",code="INVALID_BATCH")
            if line.original_issue_line_id and batch != line.original_issue_line.batch_no:
                raise DomainError('生产退料必须保留原领料批次', code='SOURCE_LINE_MISMATCH')
            line.lot=_lot(doc.company,line.material,batch,doc.document_date,line.lot.unit_cost)
            line.batch_no=batch
            line.barcode=line.lot.barcode
        line.location=None
        line.save()
    InboundPutawayAssignment.objects.filter(inbound_order=doc).delete()
    before=doc.status
    doc.status="待上架"
    doc.arrival_verified=True
    doc.arrival_note=str(payload.get("note",""))
    doc.total_quantity=sum((line.actual_quantity for line in lines.values()),Decimal("0"))
    doc.save()
    record_event(InboundOrderEvent,"inbound_order",doc,actor,"核对实际到货数量与批次；原上架分配失效",before=before,after=doc.status)
    return doc


@transaction.atomic
@inbound_command('putaway')
def assign_putaway(doc_id,payload,*,actor,version):
    doc=get_object(InboundOrder,doc_id,lock=True)
    from .source_receiving import validate_receiving_source
    validate_receiving_source(doc)
    require_state(doc,("待上架",))
    check_version(doc,version)
    if not doc.arrival_verified or doc.stock_posted:raise DomainError("请先核对到货信息",code="INVALID_STATE")
    name=str(payload.get("assigneeName","")).strip()
    if not name or len(name)>128:raise DomainError("请填写上架人员",code="INVALID_ASSIGNEE")
    entries=payload.get("lines",[])
    selected={str(row.get("id")):row for row in entries}
    if len(selected)!=len(entries):raise DomainError("上架明细不能重复",code="INVALID_LINES")
    positive=[line for line in doc.lines.all() if posting_quantity(line)>0]
    if not positive or set(selected)!={str(line.pk) for line in positive}:raise DomainError("请为全部实收物料分配库位",code="INVALID_LINES")
    for line in positive:
        location=get_object(WarehouseLocation,selected[str(line.pk)].get("locationId"))
        require_active(doc.warehouse,line.material,location)
        line.location=location
        line.save(update_fields=["location","updated_at"])
    InboundPutawayAssignment.objects.update_or_create(inbound_order=doc,defaults={"assignee_user_id":str(payload.get("assigneeUserId","")),"assignee_name":name,"source_signature":inbound_signature(doc),"assigned_by_id":actor.user_id,"assigned_by_name":actor.name,"assigned_at":timezone.now(),"completed_at":None})
    doc.save(update_fields=["updated_at"])
    record_event(InboundOrderEvent,"inbound_order",doc,actor,"分配上架人员与物料库位，尚未记账",before=doc.status,after=doc.status)
    return doc


def posting_quantity(line):
    return line.accepted_quantity if line.inbound_order.workflow_version >= 2 and line.inbound_order.purchase_order_id else line.actual_quantity


def post_inbound_lines(doc,*,actor,key,zero_cost_confirmed=False):
    if doc.stock_posted:
        raise DomainError("单据已入库，不能重复记账",code="STOCK_ALREADY_POSTED",status_code=409)
    if doc.workflow_version >= 2 and doc.purchase_order_id and not doc.quality_checked:
        raise DomainError("采购收货必须先完成质检",code="QUALITY_REQUIRED",status_code=409)
    from .source_receiving import validate_receiving_source
    validate_receiving_source(doc)
    lines=list(doc.lines.select_related("material","lot","location").order_by("material_id","lot_id","location_id","pk"))
    if not any((posting_quantity(line) or 0)>0 for line in lines):raise DomainError("没有合格品可入库",code="EMPTY_MOVEMENT")
    when=business_time(doc.document_date)
    require_zero_cost_confirmation([cost_line(doc, line, posting_quantity(line)) for line in lines if (posting_quantity(line) or 0) > 0], zero_cost_confirmed)
    for line in lines:
        quantity=posting_quantity(line)
        if not quantity:continue
        if line.location_id is None:raise DomainError("上架库位缺失",code="INVALID_LOCATION")
        require_active(doc.warehouse,line.material,line.location)
        balance=ensure_balance(material_id=line.material_id,lot_id=line.lot_id,warehouse_id=doc.warehouse_id,location_id=line.location_id)
        post_movement(MovementRequest(balance.pk,"inbound",quantity,Decimal("0"),"inbound",doc.document_no,SourceRef("inbound_order_line_id",line.pk),actor,f"inbound:{doc.pk}:{line.pk}",when,line.lot.unit_cost,when.year,when.month,doc.note,zero_cost_confirmed=zero_cost_confirmed))
    doc.stock_posted=True
    doc.purchase_posted=bool(doc.purchase_order_id)
    doc.status="已完成"
    doc.receipt_token=key
    doc.save(update_fields=["stock_posted","purchase_posted","status","receipt_token","updated_at"])
    record_event(InboundOrderEvent,"inbound_order",doc,actor,"完成实际入库并更新库存流水",before="待上架",after="已完成")
    return doc


@transaction.atomic
def complete_inbound(doc_id,*,actor,key,version=None,payload=None,zero_cost_confirmed=False):
    if payload is not None:
        def execute():
            doc=get_object(InboundOrder,doc_id,lock=True)
            check_version(doc,version)
            return complete_inbound(doc_id,actor=actor,key=key,zero_cost_confirmed=payload.get('zeroCostConfirmed',False))
        return run_inbound_command('post',doc_id,payload,actor=actor,version=version,execute=execute)
    key=command_key(key)
    lock_command("inbound_command",key)
    lock_command("inbound_complete",key)
    doc=get_object(InboundOrder,doc_id,lock=True)
    if doc.stock_posted:
        if doc.receipt_token!=key:raise DomainError("单据已由其他操作入库",code="STOCK_ALREADY_POSTED",status_code=409)
        from .inventory_costs import validate_confirmation_replay
        from ..inventory.models import InventoryLedgerEntry
        validate_confirmation_replay(InventoryLedgerEntry.objects.filter(inbound_order_line__inbound_order=doc),zero_cost_confirmed)
        return doc
    from .source_receiving import validate_receiving_source
    validate_receiving_source(doc)
    require_state(doc,("待上架",))
    assignment=InboundPutawayAssignment.objects.filter(inbound_order=doc).first()
    if not assignment or assignment.source_signature!=inbound_signature(doc):raise DomainError("上架分配缺失或已失效",code="INVALID_PUTAWAY")
    post_inbound_lines(doc,actor=actor,key=key,zero_cost_confirmed=zero_cost_confirmed)
    assignment.completed_at=timezone.now()
    assignment.save(update_fields=["completed_at","updated_at"])
    return doc
