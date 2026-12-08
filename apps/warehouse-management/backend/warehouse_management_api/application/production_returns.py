"""Return actual issued material, reserving the original issue's returnable quantity."""
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from warehouse_management_api.operations.models import InboundOrder, InboundOrderLine, InboundOrderEvent, OutboundOrderLine
from warehouse_management_api.master_data.models import Warehouse, WarehouseLocation
from ..companies.scope import validate_payload_company
from ..inventory.locking import lock_command
from .common import get_object, require_active, business_time, creator, record_event
from .contracts import command_key, document_no, parse_decimal, signature
from .errors import DomainError
from ..source_documents.field_snapshots import snapshot_values
from .inventory_costs import require_zero_cost_confirmation, cost_line


@transaction.atomic
def create_production_return(payload, *, actor):
    key=command_key(payload.get('key'))
    lock_command('production_return',key)
    warehouse=get_object(Warehouse,payload.get('warehouseId'))
    validate_payload_company(payload,warehouse,required=True)
    fingerprint=signature([payload,actor.user_id])
    existing=InboundOrder.objects.filter(registration_token=key).first()
    if existing:
        if existing.registration_signature!=fingerprint:
            raise DomainError('退料重复令牌与内容不一致',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
        return existing
    rows=payload.get('lines',[])
    if not isinstance(rows,list) or not rows or len(rows)>2000 or any(not isinstance(row,dict) for row in rows):
        raise DomainError('退料必须选择原领料明细',code='SOURCE_DOCUMENT_REQUIRED')
    ids=[str(row.get('originalIssueLineId')) for row in rows]
    if len(ids)!=len(set(ids)):raise DomainError('原领料明细不能重复',code='INVALID_LINES')
    entries=[]
    for row in sorted(rows,key=lambda row:str(row.get('originalIssueLineId'))):
        original=get_object(OutboundOrderLine,row.get('originalIssueLineId'),lock=True)
        source=original.outbound_order
        validate_payload_company(payload,source,required=True)
        if source.outbound_type!='生产领料' or not source.stock_posted:
            raise DomainError('退料必须关联已实际出库的生产领料记录',code='SOURCE_DOCUMENT_REQUIRED')
        quantity=parse_decimal(row.get('quantity'))
        reserved=original.return_lines.aggregate(total=Sum('registered_quantity'))['total'] or Decimal('0')
        if quantity<=0 or quantity>original.quantity-reserved:
            raise DomainError('退料数量必须大于零且不超过原领料剩余可退量',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
        location=get_object(WarehouseLocation,row.get('locationId'))
        require_active(warehouse,original.material,location)
        if row.get('materialId') and str(row['materialId'])!=str(original.material_id):
            raise DomainError('退料物料与原领料记录不一致',code='SOURCE_LINE_MISMATCH')
        entries.append((original,quantity,location))
    when=business_time(payload.get('date'))
    sources={entry.outbound_order_id:entry.outbound_order.document_no for entry,_,_ in entries}
    doc=InboundOrder.objects.create(company=warehouse.company,warehouse=warehouse,document_no=document_no('RK-TL'),inbound_type='退料入库',source_display='、'.join(sources.values()),source_document_id=','.join(map(str,sources)),source_valid=True,status='待上架',arrival_verified=True,document_date=when.date(),registration_token=key,registration_signature=fingerprint,total_quantity=sum((quantity for _,quantity,_ in entries),Decimal('0')),item_count=len({entry.material_id for entry,_,_ in entries}),note=str(payload.get('note','')),**creator(actor,payload))
    for index,(original,quantity,location) in enumerate(entries,1):
        InboundOrderLine.objects.create(inbound_order=doc,line_no=index,original_issue_line=original,material=original.material,material_code=original.material_code,material_name=original.material_name,specification=original.specification,unit=original.unit,lot=original.lot,batch_no=original.batch_no,barcode=original.barcode,location=location,registered_quantity=quantity,actual_quantity=quantity, **snapshot_values(original, InboundOrderLine))
    record_event(InboundOrderEvent,'inbound_order',doc,actor,'关联实际领料登记退料，待上架，尚未增加库存',after=doc.status)
    require_zero_cost_confirmation([cost_line(doc,line,line.registered_quantity) for line in doc.lines.all()], payload.get('zeroCostConfirmed',False))
    if any(original.lot.unit_cost == 0 for original,_,_ in entries):
        record_event(InboundOrderEvent,'inbound_order',doc,actor,'已确认按原批次零成本登记退料（库存未增加）',after=doc.status)
    return doc
