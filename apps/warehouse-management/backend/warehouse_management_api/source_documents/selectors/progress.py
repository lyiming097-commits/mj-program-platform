from decimal import Decimal
from django.db.models import Sum
from warehouse_management_api.operations.models import InboundOrderLine, OutboundOrderLine, PurchaseReturnLine
from warehouse_management_api.source_documents.models import ProductionFeedingLine, ProductionOutputLine, PurchaseOrderLine, SalesRequestLine, OutsourcedOrderLine
from ...application.errors import DomainError


def line_progress(kind,line_id):
    specs={
        "purchase":(PurchaseOrderLine,"ordered_quantity","historical_received_quantity",InboundOrderLine,"purchase_order_line_id","actual_quantity","inbound_order"),
        "outsourced":(OutsourcedOrderLine,"ordered_quantity",None,InboundOrderLine,"outsourced_order_line_id","actual_quantity","inbound_order"),
        "production_output":(ProductionOutputLine,"planned_quantity","historical_qualified_received_quantity",InboundOrderLine,"production_output_line_id","actual_quantity","inbound_order"),
        "production_feeding":(ProductionFeedingLine,"planned_quantity",None,OutboundOrderLine,"production_feeding_line_id","quantity","outbound_order"),
        "sales":(SalesRequestLine,"requested_quantity",None,OutboundOrderLine,"sales_request_line_id","quantity","outbound_order"),
    }
    if kind not in specs:raise DomainError("来源进度类别无效",code="INVALID_SOURCE")
    model,quantity_field,baseline,execution,relation,actual,parent=specs[kind]
    line=line_id if isinstance(line_id,model) else model.objects.get(pk=line_id)
    local=Decimal("0")
    pending=Decimal("0")
    registered=Decimal("0")
    executions=getattr(line,'_progress_executions',None)
    if executions is None:
        executions=execution.objects.filter(**{relation:line.pk}).select_related(parent)
        if kind=='sales':executions=executions.select_related('outbound_order__sales_delivery_push')
    for entry in executions:
        document=getattr(entry,parent)
        if kind=='sales' and document.sales_delivery_push_id and not document.stock_posted and not document.sales_delivery_push.source_valid:
            continue
        value=getattr(entry,actual)
        posted=value if document.stock_posted else Decimal("0")
        if parent=="inbound_order":
            if kind=="purchase" and document.workflow_version>=2:
                posted=(entry.accepted_quantity or Decimal("0")) if document.stock_posted else Decimal("0")
            pending+=value-posted
            registered+=value
        elif not document.stock_posted:
            pending+=value
        local+=posted
    returned=Decimal("0")
    if kind=="purchase":
        returns=([ret for entry in executions for ret in entry._progress_returns]
                 if hasattr(line,'_progress_executions') else
                 PurchaseReturnLine.objects.filter(original_inbound_line__purchase_order_line=line,purchase_return__status="已退回").select_related("purchase_return"))
        for ret in returns:
            if ret.purchase_return.return_type=="未入库不合格":pending-=ret.quantity
            else:local-=ret.quantity
            returned+=ret.quantity
    total=local+(getattr(line,baseline) if baseline else Decimal("0"))
    planned=getattr(line,quantity_field)
    cap = planned
    if kind == 'production_output':
        limit = line.receipt_limit_quantity if line.receipt_limit_quantity is not None else line.qualified_output_quantity
        cap = min(planned, limit) if limit is not None else planned
    return {"planned":format(planned,".6f"),"received":format(total,".6f"),"issued":format(total,".6f"),"registered":format(registered,".6f"),"pending":format(pending,".6f"),"returned":format(returned,".6f"),"remaining":format(max(Decimal("0"),cap-total-pending),".6f")}
