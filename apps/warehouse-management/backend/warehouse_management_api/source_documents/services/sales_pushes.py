"""Persist upstream delivery instructions and create unposted warehouse review records."""
from decimal import Decimal
from django.db import transaction
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from warehouse_management_api.source_documents.models import SalesDeliveryPush,SalesDeliveryPushLine,SalesRequestLine
from warehouse_management_api.operations.models import OutboundOrder,OutboundOrderLine,OutboundOrderEvent
from ...application.contracts import parse_decimal,signature,document_no
from ...application.errors import DomainError
from ...application.common import creator,record_event
from ..selectors.progress import line_progress
from ..eligibility import require_source_eligible
from .input_validation import delivery_validity
from ...companies.scope import assert_same_company
from ..field_snapshots import snapshot_values


@transaction.atomic
def load_delivery_pushes(source,rows,*,actor):
    # Serialize reservations even when called independently of snapshot import.
    assert_same_company(source)
    source=type(source).objects.select_for_update().get(pk=source.pk)
    if not isinstance(rows,list) or len(rows)>200:raise DomainError('销售下推记录格式错误',code='INVALID_DELIVERY_PUSH')
    seen=set()
    for row in rows:
        if not isinstance(row,dict):raise DomainError('销售下推记录格式错误',code='INVALID_DELIVERY_PUSH')
        valid=delivery_validity(row)
        number=str(row.get('pushNo','')).strip()
        when=parse_datetime(str(row.get('pushedAt','')))
        if not number or len(number)>128 or number in seen or not when or timezone.is_naive(when):raise DomainError('下推编号、时区时间缺失或重复',code='INVALID_DELIVERY_PUSH')
        seen.add(number)
        try:revision=int(row.get('sourceRevision',source.revision))
        except (TypeError,ValueError):raise DomainError('下推来源版本无效',code='REVISION_CONFLICT') from None
        lines=row.get('lines',[])
        if not isinstance(lines,list) or not lines or len(lines)>2000:raise DomainError('下推必须包含真实来源明细',code='INVALID_LINES')
        selected=[];ids=set()
        for entry in lines:
            if not isinstance(entry,dict):raise DomainError('下推行格式错误',code='INVALID_LINES')
            source_line=SalesRequestLine.objects.filter(sales_request=source,source_line_id=str(entry.get('sourceLineId',''))).first()
            if not source_line or source_line.pk in ids:raise DomainError('下推行不属于销售申请或重复',code='SOURCE_LINE_MISMATCH')
            ids.add(source_line.pk);quantity=parse_decimal(entry.get('quantity'))
            if quantity<=0:raise DomainError('下推数量必须为正',code='INVALID_QUANTITY')
            selected.append((source_line,quantity))
        digest=signature([str(source.pk),number,revision,when,[(str(line.pk),str(quantity)) for line,quantity in selected]])
        existing=SalesDeliveryPush.objects.select_for_update().filter(company=source.company,push_no=number).first()
        if existing:
            if existing.snapshot_signature!=digest:raise DomainError('已下推的销售需求不能由仓库改写，请撤回后使用新下推编号',code='DELIVERY_PUSH_IMMUTABLE',status_code=409)
            if valid and not existing.source_valid:
                require_source_eligible(source, 'outbound', require_delivery=False)
                if revision != source.revision:
                    raise DomainError('恢复下推必须基于当前来源版本',code='REVISION_CONFLICT',status_code=409)
                for line,quantity in selected:
                    if quantity>Decimal(line_progress('sales',line.pk)['remaining']):raise DomainError('恢复下推将超出当前销售需求',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
            if existing.source_valid!=valid:existing.source_valid=valid;existing.save(update_fields=['source_valid','updated_at'])
            continue
        if not valid:
            raise DomainError('撤回只能更新已存在的销售下推，不能创建无效下推',code='INVALID_DELIVERY_PUSH',status_code=409)
        require_source_eligible(source, 'outbound', require_delivery=False)
        approval=source.approvals.filter(revision=revision,status='已通过').first()
        if revision!=source.revision or source.current_approval_status!='已通过' or not source.source_valid or not approval:
            raise DomainError('销售下推必须基于当前有效审批',code='SOURCE_DOCUMENT_INVALID',status_code=409)
        for line,quantity in selected:
            if quantity>Decimal(line_progress('sales',line.pk)['remaining']):raise DomainError('下推数量超过销售剩余需求（含待出库）',code='SOURCE_QUANTITY_EXCEEDED',status_code=409)
        push=SalesDeliveryPush.objects.create(company=source.company,sales_request=source,push_no=number,source_revision=revision,source_valid=valid,pushed_at=when,note=str(row.get('note','')),snapshot_signature=digest)
        doc=OutboundOrder.objects.create(company=source.company,document_no=document_no('CK-XS'),outbound_type='销售出库',sales_request=source,sales_delivery_push=push,sales_approval=approval,sales_order_no=source.sales_order_no,target_name=source.customer_name,document_date=when.date(),status='待审核',source_valid=True,source_document_id=str(push.pk),source_display=number,total_quantity=sum((quantity for _,quantity in selected),Decimal('0')),item_count=len({line.material_id for line,_ in selected}),**creator(actor))
        for name, value in snapshot_values(source, OutboundOrder).items():
            setattr(doc, name, value)
        doc.source_approval_flag = True
        doc.source_approved_by_id = approval.approver_user_id
        doc.source_approved_by_name = approval.approver_name
        doc.source_approved_at = approval.decided_at
        doc.save()
        for index,(line,quantity) in enumerate(selected,1):
            pushed_line=SalesDeliveryPushLine.objects.create(delivery_push=push,sales_request_line=line,quantity=quantity)
            OutboundOrderLine.objects.create(outbound_order=doc,line_no=index,material=line.material,material_code=line.material_code,material_name=line.material_name,specification=line.specification,unit=line.unit,quantity=quantity,sales_request_line=line,sales_delivery_push_line=pushed_line,source_unit_price=line.unit_price, **snapshot_values(line, OutboundOrderLine))
        record_event(OutboundOrderEvent,'outbound_order',doc,actor,'接收销售下推，待仓库审核；尚未备货或扣减库存',after=doc.status)
