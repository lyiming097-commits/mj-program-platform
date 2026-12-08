from collections import defaultdict
from decimal import Decimal

from django.db import transaction

from warehouse_management_api.inventory.models import InventoryBalance
from warehouse_management_api.master_data.models import Warehouse
from warehouse_management_api.operations.models import OutboundOrder, OutboundOrderEvent, OutboundOrderLine
from warehouse_management_api.source_documents.models import SalesRequest, SalesRequestApproval, SalesRequestLine
from ..inventory.locking import lock_command
from ..application.contracts import command_key,parse_decimal,document_no,assert_version
from ..source_documents.selectors.progress import line_progress
from ..inventory.posting import MovementRequest,SourceRef,post_movement
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .common import business_time,record_event,require_active,get_object,creator,check_version,require_state
from .creation_commands import idempotent_creation
from ..inventory.availability import available_quantity
from ..inventory.reservations.readiness import own_credit, require_ready


def post_outbound_lines(doc,*,actor,key):
    if doc.stock_posted:raise DomainError('出库单已记账',code='STOCK_ALREADY_POSTED',status_code=409)
    require_ready(doc)
    lines=list(doc.lines.select_related("balance","material","lot","location").order_by("balance_id","pk"))
    if not lines:raise DomainError("出库单没有明细",code="INVALID_LINES")
    balance_ids={line.balance_id for line in lines}
    balances={row.pk:row for row in InventoryBalance.objects.select_for_update(of=("self",)).filter(pk__in=balance_ids).select_related("material","lot","warehouse","location").order_by("pk")}
    totals=defaultdict(lambda:Decimal("0"))
    credits=defaultdict(lambda:Decimal("0"))
    for line in lines:
        balance=balances.get(line.balance_id)
        mixed_sales=doc.workflow_version>=2 and bool(doc.sales_delivery_push_id)
        if balance is None or (not mixed_sales and balance.warehouse_id!=doc.warehouse_id) or balance.material_id!=line.material_id or balance.lot_id!=line.lot_id or balance.location_id!=line.location_id:
            raise DomainError("出库明细库存维度不一致",code="SOURCE_LINE_MISMATCH")
        require_active(balance.warehouse,balance.material,balance.location)
        validate_payload_company({'companyId':str(doc.company_id)},balance,required=True)
        totals[balance.pk]+=line.quantity
        credits[balance.pk]+=own_credit(line)
    for ident,total in totals.items():
        balance=balances[ident]
        if balance.status not in ('正常','低于安全线') or total>available_quantity(balance)+credits[ident]:
            raise DomainError("所选批次累计出库超过可用库存",code="INSUFFICIENT_STOCK",status_code=409)
    when=business_time(doc.document_date)
    before=doc.status
    for line in lines:
        balance=balances[line.balance_id]
        post_movement(MovementRequest(balance.pk,"outbound",-line.quantity,Decimal("0"),"outbound",doc.document_no,SourceRef("outbound_order_line_id",line.pk),actor,f"outbound:{doc.pk}:{line.pk}",when,balance.lot.unit_cost,when.year,when.month,doc.note))
    doc.stock_posted=True
    doc.status="已出库"
    doc.receipt_token=key
    doc.save(update_fields=["stock_posted","status","receipt_token","updated_at"])
    record_event(OutboundOrderEvent,"outbound_order",doc,actor,"登记实际出库，库存与流水已更新",before=before,after=doc.status)
    return doc


def _shipment_rows(payload):
    rows=payload.get("lines")
    if not isinstance(rows,list) or not rows or len(rows)>2000:raise DomainError("出库必须有有效明细",code="INVALID_LINES")
    normalized=[]
    for row in rows:
        if not isinstance(row,dict):raise DomainError("出库明细格式错误",code="INVALID_LINES")
        quantity=parse_decimal(row.get("quantity"))
        if quantity<=0:raise DomainError("出库数量必须大于零",code="INVALID_QUANTITY")
        normalized.append((row,quantity))
    return normalized


def ship_sales(request_id,payload,*,actor,key):
    from .sales_shipments import open_sales_shipment
    return open_sales_shipment(request_id,payload,actor=actor,key=key)

@transaction.atomic
@idempotent_creation('outbound_order')
def create_outbound(payload,*,actor):
    if payload.get("outboundType","其他出库")!="其他出库":raise DomainError("请从有效的生产、销售或调拨来源办理",code="SOURCE_DOCUMENT_REQUIRED")
    warehouse=get_object(Warehouse,payload.get("warehouseId"))
    validate_payload_company(payload,warehouse,required=True)
    when=business_time(payload.get("date"))
    rows=_shipment_rows(payload)
    doc=OutboundOrder.objects.create(document_no=document_no("CK"),outbound_type="其他出库",source_display=str(payload.get("sourceDisplay","")),source_document_id=str(payload.get("sourceDocumentId","")),warehouse=warehouse,document_date=when.date(),target_name=str(payload.get("targetName","")),receiver_name=str(payload.get("receiverName","")),note=str(payload.get("note","")),status="待审核",total_quantity=sum((q for _,q in rows),Decimal("0")),item_count=len(rows),**creator(actor,payload))
    totals={}
    for index,(row,quantity) in enumerate(rows,1):
        balance=get_object(InventoryBalance,row.get("balanceId"))
        if balance.warehouse_id!=warehouse.pk:raise DomainError("库存不属于所选发货仓库",code="SOURCE_LINE_MISMATCH")
        require_active(warehouse,balance.material,balance.location)
        totals[balance.pk]=totals.get(balance.pk,Decimal('0'))+quantity
        if balance.status not in ('正常','低于安全线') or totals[balance.pk]>available_quantity(balance):
            raise DomainError('同一库位 / 批次的合计数量超过可用库存或库存已锁定',code='INSUFFICIENT_STOCK',status_code=409)
        from .document_descriptions import description_values
        OutboundOrderLine.objects.create(outbound_order=doc,line_no=index,material=balance.material,material_code=balance.material.code,material_name=balance.material.name,specification=balance.material.specification,unit=balance.material.unit,balance=balance,lot=balance.lot,batch_no=balance.lot.batch_no,location=balance.location,barcode=balance.lot.barcode,quantity=quantity, **description_values(row, OutboundOrderLine, line=True))
    from .document_descriptions import save_descriptions
    save_descriptions(doc, payload)
    record_event(OutboundOrderEvent,"outbound_order",doc,actor,"创建其他出库单",after=doc.status)
    return doc


@transaction.atomic
def approve_outbound(doc_id,*,actor,version):
    doc=get_object(OutboundOrder,doc_id,lock=True)
    require_state(doc,("待审核",))
    check_version(doc,version)
    require_ready(doc)
    if doc.sales_delivery_push_id:
        from .sales_shipments import validate_sales_source
        validate_sales_source(doc)
    elif doc.outbound_type!="其他出库":raise DomainError("来源业务审批不能由通用按钮绕过",code="SOURCE_DOCUMENT_REQUIRED")
    doc.status="待出库" if doc.sales_delivery_push_id else "待拣货"
    doc.save(update_fields=["status","updated_at"])
    record_event(OutboundOrderEvent,"outbound_order",doc,actor,"仓库审核通过，尚未扣减库存",before="待审核",after=doc.status)
    return doc


@transaction.atomic
def post_outbound(doc_id,*,actor,key):
    key=command_key(key)
    lock_command("outbound_post",key)
    doc=get_object(OutboundOrder,doc_id,lock=True)
    if doc.stock_posted:
        if doc.receipt_token!=key:raise DomainError("出库单已由其他操作记账",code="STOCK_ALREADY_POSTED",status_code=409)
        return doc
    require_state(doc,("待拣货","待出库"))
    if doc.sales_delivery_push_id:
        from .sales_shipments import validate_sales_source
        validate_sales_source(doc)
        if not doc.prepared:raise DomainError('请先完成备货',code='PREPARATION_REQUIRED')
    elif doc.outbound_type!="其他出库":raise DomainError("请从对应有效来源办理出库",code="SOURCE_DOCUMENT_REQUIRED")
    return post_outbound_lines(doc,actor=actor,key=key)


@transaction.atomic
def archive_outbound(doc_id,*,actor,version):
    doc=get_object(OutboundOrder,doc_id,lock=True)
    require_state(doc,("已出库",))
    check_version(doc,version)
    if not doc.stock_posted:raise DomainError("未记账出库不能归档",code="INVALID_STATE")
    doc.status="已完成"
    doc.save(update_fields=["status","updated_at"])
    record_event(OutboundOrderEvent,"outbound_order",doc,actor,"完成出库归档，不重复扣库存",before="已出库",after=doc.status)
    return doc
