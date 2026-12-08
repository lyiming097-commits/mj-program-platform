"""Warehouse review, preparation and posting of immutable sales delivery pushes."""
from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.db.models import Q
from django.utils import timezone
from warehouse_management_api.inventory.models import InventoryBalance
from warehouse_management_api.source_documents.models import SalesRequest,SalesDeliveryPush
from warehouse_management_api.operations.models import OutboundOrder,OutboundOrderEvent
from ..companies.scope import validate_payload_company,assert_same_company
from .common import get_object,require_active,require_state,check_version,record_event
from .errors import DomainError
from .contracts import command_key
from ..source_documents.eligibility import require_source_eligible
from ..inventory.availability import available_quantity


def validate_sales_source(doc):
    if not doc.sales_request_id or not doc.sales_delivery_push_id:
        raise DomainError('请从有效销售下推记录办理',code='DELIVERY_PUSH_REQUIRED')
    source=get_object(SalesRequest,doc.sales_request_id,lock=True)
    push=get_object(SalesDeliveryPush,doc.sales_delivery_push_id,lock=True)
    require_source_eligible(source, 'outbound')
    if not source.source_valid or source.current_approval_status!='已通过' or not push.source_valid:
        raise DomainError('销售来源或下推已失效、撤回或未批准',code='SOURCE_DOCUMENT_INVALID',status_code=409)
    approval=doc.sales_approval
    if source.revision!=push.source_revision or not approval or approval.revision!=source.revision or approval.status!='已通过':
        raise DomainError('销售下推或审批版本已变化',code='REVISION_CONFLICT',status_code=409)
    assert_same_company(source,push,doc)
    for line in doc.lines.select_related('sales_delivery_push_line'):
        original=line.sales_delivery_push_line
        if not original or original.delivery_push_id!=push.pk or original.sales_request_line_id!=line.sales_request_line_id or original.quantity!=line.quantity or original.sales_request_line.material_id!=line.material_id:
            raise DomainError('销售需求与下推明细不一致',code='SOURCE_LINE_MISMATCH')
        reserved=original.sales_request_line.outbound_order_lines_sales_request_line_id.filter(Q(outbound_order__stock_posted=True)|Q(outbound_order__sales_delivery_push__source_valid=True)|Q(outbound_order__sales_delivery_push__isnull=True)).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
        if reserved>original.sales_request_line.requested_quantity:
            raise DomainError('销售累计出库与待出库超过当前需求',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
    return source


@transaction.atomic
def open_sales_shipment(request_id,payload,*,actor,key):
    command_key(key)
    source=get_object(SalesRequest,request_id,lock=True)
    validate_payload_company(payload,source,required=True)
    if not source.source_valid or source.current_approval_status!='已通过':raise DomainError('销售申请无效或未批准',code='SOURCE_DOCUMENT_INVALID',status_code=409)
    push=get_object(SalesDeliveryPush,payload.get('pushId'),lock=True)
    if push.sales_request_id!=source.pk:raise DomainError('下推不属于该销售来源',code='SOURCE_LINE_MISMATCH')
    doc=get_object(OutboundOrder,push.outbound_order.pk,lock=True)
    validate_sales_source(doc)
    if payload.get('lines'):
        raise DomainError('销售需求以有效下推为准，仓库不能重写数量',code='DELIVERY_PUSH_IMMUTABLE')
    return doc


@transaction.atomic
def prepare_sales_shipment(doc_id,payload,*,actor,version):
    doc=get_object(OutboundOrder,doc_id,lock=True)
    validate_payload_company(payload,doc,required=True)
    require_state(doc,('待出库',));check_version(doc,version)
    validate_sales_source(doc)
    rows=payload.get('lines',[])
    entries={str(line.pk):line for line in doc.lines.all()}
    ids=[str(row.get('id')) for row in rows]
    if len(ids)!=len(set(ids)) or set(ids)!=set(entries):raise DomainError('请逐项选择全部下推物料的库存位置',code='INVALID_LINES')
    totals=defaultdict(lambda:Decimal('0'));balances={}
    for row in rows:
        line=entries[str(row['id'])]
        balance=get_object(InventoryBalance,row.get('balanceId'))
        require_active(balance.warehouse,balance.material,balance.location)
        assert_same_company(doc,balance)
        if balance.material_id!=line.material_id or balance.material.unit!=line.unit:
            raise DomainError('备货库存与下推物料不一致',code='SOURCE_LINE_MISMATCH')
        totals[balance.pk]+=line.quantity;balances[balance.pk]=balance
        line.balance=balance;line.lot=balance.lot;line.location=balance.location;line.batch_no=balance.lot.batch_no;line.barcode=balance.lot.barcode
        line.save()
    for ident,quantity in totals.items():
        balance=balances[ident]
        if quantity>available_quantity(balance):
            raise DomainError('备货批次已锁定或可用库存不足',code='INSUFFICIENT_STOCK',status_code=409)
    doc.warehouse=next(iter(balances.values())).warehouse
    doc.prepared=True;doc.prepared_by=actor.name;doc.prepared_at=timezone.now();doc.save()
    record_event(OutboundOrderEvent,'outbound_order',doc,actor,'保存销售备货批次与库位，尚未扣减库存',before=doc.status,after=doc.status)
    return doc
