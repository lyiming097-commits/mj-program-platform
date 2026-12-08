"""Post the explicitly entered actual consumption for one completed outsourced receipt."""
from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from warehouse_management_api.operations.models import InboundOrder,InboundOrderEvent,OutboundOrder,OutboundOrderLine
from warehouse_management_api.source_documents.outsourced import OutsourcedOrder,OutsourcedFeedingLine
from warehouse_management_api.inventory.models import InventoryBalance
from ..companies.scope import validate_payload_company,assert_same_company
from ..inventory.locking import lock_command
from .common import get_object,require_active,creator,record_event
from .contracts import command_key,signature,parse_decimal,document_no
from .errors import DomainError
from .outbound_posting import post_outbound_lines
from ..source_documents.field_snapshots import snapshot_values


@transaction.atomic
def consume_outsourced(receipt_id,payload,*,actor,key):
    key=command_key(key);lock_command('outsourced_consumption',key)
    initial=get_object(InboundOrder,receipt_id)
    source=get_object(OutsourcedOrder,initial.outsourced_order_id,lock=True)
    receipt=get_object(InboundOrder,receipt_id,lock=True)
    validate_payload_company(payload,receipt,required=True)
    digest=signature([str(receipt.pk),actor.user_id,payload.get('lines'),payload.get('note','')])
    if OutboundOrder.objects.filter(receipt_token=key).exclude(outsourced_receipt=receipt).exists():
        raise DomainError('令牌属于其他出库业务',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
    existing=list(receipt.consumption_orders.all())
    if existing:
        if any(doc.registration_signature!=digest for doc in existing) or not any(doc.receipt_token==key for doc in existing):raise DomainError('该委外入库已登记实际耗用',code='ALREADY_SUBMITTED',status_code=409)
        return receipt
    from ..source_documents.eligibility import require_source_eligible
    require_source_eligible(source, 'inbound')
    if not receipt.stock_posted:raise DomainError('请先完成有效委外来源的入库',code='SOURCE_DOCUMENT_INVALID')
    if receipt.source_revision!=source.revision:raise DomainError('原委外来源版本已变化，请核对来源后办理',code='REVISION_CONFLICT',status_code=409)
    rows=payload.get('lines',[])
    if not isinstance(rows,list) or not rows or len(rows)>2000:raise DomainError('请填写实际耗用明细',code='INVALID_LINES')
    grouped=defaultdict(list);seen=set()
    for row in rows:
        feeding=get_object(OutsourcedFeedingLine,row.get('feedingLineId'))
        balance=get_object(InventoryBalance,row.get('balanceId'))
        if feeding.outsourced_order_id!=source.pk or feeding.material_id!=balance.material_id or feeding.unit!=balance.material.unit:raise DomainError('耗用库存与原委外用料不一致',code='SOURCE_LINE_MISMATCH')
        assert_same_company(source,balance);require_active(balance.warehouse,balance.material,balance.location)
        pair=(feeding.pk,balance.pk)
        if pair in seen:raise DomainError('耗用明细重复',code='INVALID_LINES')
        seen.add(pair);quantity=parse_decimal(row.get('quantity'))
        if quantity:grouped[balance.warehouse_id].append((feeding,balance,quantity))
    if not grouped:raise DomainError('实际耗用均为零，不生成空出库单',code='INVALID_QUANTITY')
    for index,(warehouse,entries) in enumerate(sorted(grouped.items())):
        doc=OutboundOrder.objects.create(company=receipt.company,document_no=document_no('CK-WW'),outbound_type='委外实际耗用',outsourced_receipt=receipt,registration_signature=digest,source_valid=True,source_display=source.document_no,source_document_id=str(source.pk),warehouse_id=warehouse,document_date=timezone.localdate(),status='待拣货',total_quantity=sum((q for _,_,q in entries),Decimal('0')),item_count=len({f.material_id for f,_,_ in entries}),note=str(payload.get('note','')),**creator(actor), **snapshot_values(source, OutboundOrder))
        for number,(feeding,balance,quantity) in enumerate(entries,1):
            material=balance.material
            OutboundOrderLine.objects.create(outbound_order=doc,line_no=number,outsourced_feeding_line=feeding,material=material,material_code=material.code,material_name=material.name,specification=material.specification,unit=material.unit,balance=balance,lot=balance.lot,location=balance.location,batch_no=balance.lot.batch_no,quantity=quantity, **snapshot_values(feeding, OutboundOrderLine))
        # Only the first split owns the client token. Other splits have stable derived keys.
        from uuid import uuid5
        post_outbound_lines(doc,actor=actor,key=key if index==0 else uuid5(key,str(warehouse)))
    record_event(InboundOrderEvent,'inbound_order',receipt,actor,'按回单实际耗用登记委外出库，未使用自动耗用公式',before=receipt.status,after=receipt.status)
    return receipt
