"""Rejected receipts reserve replenishment until actual return; posted returns use outbound posting."""
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from warehouse_management_api.operations.models import InboundOrder, PurchaseReturn, PurchaseReturnLine, PurchaseReturnEvent, OutboundOrder, OutboundOrderLine
from warehouse_management_api.inventory.models import InventoryBalance
from ..companies.scope import validate_payload_company, assert_same_company
from ..inventory.locking import lock_command
from .common import get_object, business_time, record_event, require_state, check_version, require_active
from .contracts import command_key, document_no, signature, parse_decimal
from .errors import DomainError
from .outbound_posting import post_outbound_lines


@transaction.atomic
def create_purchase_return(payload, *, actor):
    key=command_key(payload.get('key'))
    lock_command('purchase_return',key)
    original=get_object(InboundOrder,payload.get('inboundId'),lock=True)
    company=validate_payload_company(payload,original,required=True)
    if not original.purchase_order_id:
        raise DomainError('退货必须关联真实采购收货记录',code='SOURCE_DOCUMENT_REQUIRED')
    get_object(type(original.purchase_order),original.purchase_order_id,lock=True)
    fingerprint=signature({k:v for k,v in payload.items() if k not in ('key','version') } | {'actor':actor.user_id})
    existing=PurchaseReturn.objects.filter(company=company,creation_token=key).first()
    if existing:
        if existing.creation_signature!=fingerprint:
            raise DomainError('操作令牌与退货内容不同',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
        return existing
    kind=payload.get('returnType')
    if kind not in ('未入库不合格','入库后退货'):
        raise DomainError('请选择有效退货类型',code='INVALID_RETURN_TYPE')
    if kind=='未入库不合格' and not original.quality_checked:
        raise DomainError('请先完成采购质检',code='QUALITY_REQUIRED')
    if kind=='入库后退货' and not original.stock_posted:
        raise DomainError('原单尚未入库，不能办理入库后退货',code='INVALID_STATE')
    rows=payload.get('lines',[])
    ids=[str(row.get('inboundLineId')) for row in rows]
    if not rows or len(rows)>2000 or len(ids)!=len(set(ids)):
        raise DomainError('请选择不重复的退货明细',code='INVALID_LINES')
    entries=[]
    originals={str(line.pk):line for line in original.lines.all()}
    for row in rows:
        line=originals.get(str(row.get('inboundLineId')))
        if not line:raise DomainError('退货行不属于原收货单',code='SOURCE_LINE_MISMATCH')
        quantity=parse_decimal(row.get('quantity'))
        allocated=PurchaseReturnLine.objects.filter(original_inbound_line=line,purchase_return__return_type=kind).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
        limit=(line.rejected_quantity or Decimal('0')) if kind=='未入库不合格' else (line.accepted_quantity if original.workflow_version>=2 else line.actual_quantity)
        if quantity<=0 or quantity>limit-allocated:
            raise DomainError('退货数量必须为正且不超过原行剩余可退数量',code='RETURN_QUANTITY_EXCEEDED',status_code=409)
        balance=None
        if kind=='入库后退货':
            balance=get_object(InventoryBalance,row.get('balanceId'),lock=True)
            assert_same_company(original,balance)
            if balance.material_id!=line.material_id or balance.lot_id!=line.lot_id or balance.warehouse_id!=original.warehouse_id:
                raise DomainError('请选原入库物料与批次的可用库存',code='SOURCE_LINE_MISMATCH')
            require_active(balance.warehouse,balance.material,balance.location)
            from ..inventory.availability import available_quantity
            if quantity>available_quantity(balance):
                raise DomainError('退货数量超过可用库存',code='INSUFFICIENT_STOCK',status_code=409)
        entries.append((line,balance,quantity))
    doc=PurchaseReturn.objects.create(company=company,document_no=document_no('TH-PO'),purchase_order=original.purchase_order,original_inbound=original,return_type=kind,document_date=business_time(payload.get('date')).date(),owner_name=str(payload.get('ownerName') or actor.name),note=str(payload.get('note','')),total_quantity=sum((q for _,_,q in entries),Decimal('0')),creation_token=key,creation_signature=fingerprint,created_by_id=actor.user_id,created_by_name=actor.name)
    for line,balance,quantity in entries:PurchaseReturnLine.objects.create(purchase_return=doc,original_inbound_line=line,balance=balance,quantity=quantity)
    record_event(PurchaseReturnEvent,'purchase_return',doc,actor,'创建采购退货依据，尚未扣库或释放补货额度',after=doc.status)
    return doc


@transaction.atomic
def handoff_purchase_return(doc_id,payload,*,actor):
    doc=get_object(PurchaseReturn,doc_id,lock=True)
    validate_payload_company(payload,doc,required=True)
    key=command_key(payload.get('key'))
    if doc.handoff_token:
        if doc.handoff_token!=key:raise DomainError('退货已下推',code='ALREADY_SUBMITTED',status_code=409)
        return doc
    require_state(doc,('待下推',))
    check_version(doc,payload.get('version'))
    doc.status='已下推';doc.handoff_token=key;doc.save()
    record_event(PurchaseReturnEvent,'purchase_return',doc,actor,'已下推采购处理，尚未确认供应商实际收货，不释放补货额度',before='待下推',after='已下推')
    return doc


@transaction.atomic
def confirm_purchase_return(doc_id,payload,*,actor):
    doc=get_object(PurchaseReturn,doc_id,lock=True)
    validate_payload_company(payload,doc,required=True)
    get_object(type(doc.purchase_order),doc.purchase_order_id,lock=True)
    key=command_key(payload.get('key'))
    if doc.return_token:
        if doc.return_token!=key:raise DomainError('退货已确认，不能重复办理',code='STOCK_ALREADY_POSTED',status_code=409)
        return doc
    require_state(doc,('已下推',))
    check_version(doc,payload.get('version'))
    if doc.return_type=='入库后退货':
        original=doc.original_inbound
        outbound=OutboundOrder.objects.create(company=doc.company,document_no=document_no('CK-TH'),outbound_type='采购退货',source_display=doc.document_no,source_document_id=str(doc.pk),source_valid=True,warehouse=original.warehouse,document_date=doc.document_date,status='待出库',target_name=doc.purchase_order.supplier_name,total_quantity=doc.total_quantity,item_count=doc.lines.count(),owner_name=doc.owner_name,note=doc.note,created_by_id=actor.user_id,created_by_name=actor.name)
        for index,row in enumerate(doc.lines.select_related('original_inbound_line','balance').order_by('pk'),1):
            line=row.original_inbound_line;balance=row.balance
            if balance is None:raise DomainError('原退货批次已失效',code='SOURCE_LINE_MISMATCH')
            OutboundOrderLine.objects.create(outbound_order=outbound,line_no=index,material=line.material,material_code=line.material_code,material_name=line.material_name,specification=line.specification,unit=line.unit,balance=balance,lot=balance.lot,batch_no=balance.lot.batch_no,barcode=balance.lot.barcode,location=balance.location,quantity=row.quantity)
        post_outbound_lines(outbound,actor=actor,key=key)
        doc.outbound_order=outbound
    doc.status='已退回';doc.return_token=key;doc.save()
    record_event(PurchaseReturnEvent,'purchase_return',doc,actor,'确认实际退回；'+('已扣减原批次库存并释放补货额度' if doc.outbound_order_id else '不合格品未入库，无库存扣减，现释放对应补货额度'),before='已下推',after='已退回')
    return doc
