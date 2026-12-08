"""Register source quantities atomically; receiving never posts inventory."""
from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from warehouse_management_api.source_documents.models import PurchaseOrder, PurchaseOrderLine, ProductionTask, ProductionOutputLine, OutsourcedOrder, OutsourcedOrderLine
from warehouse_management_api.operations.models import InboundOrder, InboundOrderLine, InboundOrderEvent
from warehouse_management_api.master_data.models import Warehouse, WarehouseLocation
from warehouse_management_api.inventory.models import InventoryLot
from ..companies.scope import validate_payload_company
from ..inventory.locking import lock_command
from ..source_documents.selectors.progress import line_progress
from ..source_documents.eligibility import require_source_eligible, receipt_source_issue
from .common import get_object, require_active, business_time, creator, record_event
from .contracts import command_key, document_no, signature, parse_decimal
from .errors import DomainError, command_context
from .inbound_posting import _lot
from ..source_documents.field_snapshots import snapshot_values
from .inventory_costs import inventory_cost, require_zero_cost_confirmation, cost_line

SOURCES={
    'purchase':(PurchaseOrder,PurchaseOrderLine,'purchase_order','purchase_order_line','采购入库','document_no'),
    'production_output':(ProductionTask,ProductionOutputLine,'production_task','production_output_line','生产完工入库','task_no'),
    'outsourced':(OutsourcedOrder,OutsourcedOrderLine,'outsourced_order','outsourced_order_line','委外入库','document_no'),
}


def validate_receiving_source(doc):
    from ..integrations.procurement.finished_inbounds.guards import validate_source
    validate_source(doc)
    issue = receipt_source_issue(doc)
    if issue:
        raise DomainError(issue[1], code='REVISION_CONFLICT' if issue[0] == 'REVISION_CONFLICT' else 'SOURCE_DOCUMENT_INVALID', status_code=409)
    for kind,(model,_,relation,_,_,_) in SOURCES.items():
        source_id=getattr(doc,relation+'_id')
        if not source_id:continue
        source=get_object(model,source_id,lock=True)
        from ..integrations.procurement.eligibility import require_local_source
        require_local_source(source, doc.warehouse)
        issue = receipt_source_issue(doc, source)
        if issue:
            raise DomainError(issue[1], code='REVISION_CONFLICT' if issue[0] == 'REVISION_CONFLICT' else 'SOURCE_DOCUMENT_INVALID', status_code=409)
        validate_payload_company({'companyId':str(doc.company_id)},source,required=True)


@transaction.atomic
def register_receiving(kind,source_id,payload,*,actor,key):
    model,line_model,relation,line_relation,label,number_field=SOURCES[kind]
    key=command_key(key)
    lock_command('inbound_command',key)
    lock_command('source_registration',key)
    source=get_object(model,source_id,lock=True)
    validate_payload_company(payload,source,required=True)
    when=business_time(payload.get('date'))
    rows=payload.get('lines',[])
    if not isinstance(rows,list) or not rows or len(rows)>2000 or any(not isinstance(row,dict) for row in rows):
        raise DomainError('请选择有效来源明细',code='INVALID_LINES')
    ids=[str(row.get('lineId')) for row in rows]
    if len(ids)!=len(set(ids)):raise DomainError('来源行不能重复',code='INVALID_LINES')
    content=[kind,str(source.pk),actor.user_id,when.date(),creator(actor,payload)['owner_name'],payload.get('note',''),rows,payload.get('warehouseId'),payload.get('locationId')]
    if payload.get('revision') is not None:
        content.append({'revision':str(payload['revision'])})
    if 'zeroCostConfirmed' in payload:
        content.append({'zeroCostConfirmed':payload['zeroCostConfirmed']})
    fingerprint=signature(content)
    existing=list(InboundOrder.objects.filter(registration_token=key).order_by('pk'))
    if existing:
        if any(doc.registration_signature!=fingerprint for doc in existing):
            raise DomainError('同一操作令牌的收货内容不同',code='DUPLICATE_IDEMPOTENCY_KEY',status_code=409)
        return existing
    from .inbound_commands import command_event
    command_event(key, fingerprint, 'source_registration')
    if payload.get('revision') is not None and str(payload['revision']) != str(source.revision):
        raise DomainError('来源版本已变化，请重新核对收货内容',code='REVISION_CONFLICT',status_code=409)
    require_source_eligible(source, 'inbound')
    from ..integrations.procurement.eligibility import require_local_source
    require_local_source(source)
    groups=defaultdict(list)
    for row in sorted(rows,key=lambda row:str(row.get('lineId'))):
        line=get_object(line_model,row.get('lineId'),lock=True)
        if getattr(line,relation+'_id')!=source.pk:raise DomainError('明细不属于该来源',code='SOURCE_LINE_MISMATCH')
        with command_context(f'物料 {line.material_code or line.material.code} {line.material_name or line.material.name}'):
            quantity=parse_decimal(row.get('quantity'))
            if quantity<=0:raise DomainError('本次数量必须大于零',code='INVALID_QUANTITY')
            if quantity>Decimal(line_progress(kind,line.pk)['remaining']):
                raise DomainError('本次收货超过来源剩余额度（包含待质检、待上架占用）',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
            warehouse=get_object(Warehouse,row.get('warehouseId',payload.get('warehouseId')))
            require_local_source(source, warehouse)
            location=get_object(WarehouseLocation,row.get('locationId',payload.get('locationId')))
            require_active(warehouse,line.material,location)
            if kind=='purchase' and not source.warehouse_scopes.filter(warehouse=warehouse).exists():raise DomainError('不在采购允许收货仓库范围',code='INVALID_WAREHOUSE_SCOPE')
            if line.unit!=line.material.unit:raise DomainError('暂不支持单位换算',code='UNIT_CONVERSION_UNSUPPORTED')
            batch=str(row.get('batchNo') or f'RK-{when:%Y%m%d}-{key.hex[:12].upper()}').strip()
            if not batch or len(batch)>128:raise DomainError('批次编号无效',code='INVALID_BATCH')
            cost=inventory_cost(row['unitCost'] if 'unitCost' in row else getattr(line,'unit_price',None))
            groups[(warehouse.pk,location.pk)].append((line,quantity,batch,cost))
    documents=[]
    status='待质检' if kind=='purchase' else '待上架'
    for (warehouse,location),entries in sorted(groups.items()):
        doc=InboundOrder.objects.create(**{relation:source},document_no=document_no('RK'),inbound_type=label,company=source.company,warehouse_id=warehouse,default_location_id=location,status=status,document_date=when.date(),source_valid=True,source_revision=source.revision,source_document_id=source.source_document_id or str(source.pk),source_display=getattr(source,number_field),task_no=getattr(source,'task_no',''),party_name=getattr(source,'supplier_name',getattr(source,'workshop_name','')),arrival_verified=True,registration_token=key,registration_signature=fingerprint,note=str(payload.get('note','')),total_quantity=sum((q for _,q,_,_ in entries),Decimal('0')),item_count=len({line.material_id for line,_,_,_ in entries}),**creator(actor,payload))
        for name, value in snapshot_values(source, InboundOrder).items():
            setattr(doc, name, value)
        doc.save()
        for index,(line,quantity,batch,cost) in enumerate(entries,1):
            lot=_lot(source.company,line.material,batch,when.date(),cost)
            snapshot = snapshot_values(line, InboundOrderLine)
            if kind == 'purchase':
                snapshot.update(source_tax_inclusive_unit_price=line.tax_inclusive_unit_price,
                                source_price_tax_total=line.price_tax_total)
            InboundOrderLine.objects.create(**{line_relation:line},inbound_order=doc,line_no=index,material=line.material,material_code=line.material_code,material_name=line.material_name,specification=line.specification,unit=line.unit,lot=lot,batch_no=batch,barcode=lot.barcode,location_id=location,registered_quantity=quantity,actual_quantity=quantity,source_unit_price=getattr(line,'unit_price',None), **snapshot)
        record_event(InboundOrderEvent,'inbound_order',doc,actor,'登记来源收货，'+status+'，尚未增加库存',after=status)
        documents.append(doc)
    require_zero_cost_confirmation([cost_line(doc,line,line.registered_quantity) for doc in documents for line in doc.lines.all()], payload.get('zeroCostConfirmed',False))
    for doc in documents:
        if any(line.lot.unit_cost == 0 for line in doc.lines.all()):
            record_event(InboundOrderEvent,'inbound_order',doc,actor,'已确认按零成本登记（库存未增加）',after=doc.status)
    return documents
