"""SQL progress aggregates used to filter/sort sources before loading their lines."""
from django.db.models import Case, Count, DecimalField, F, Max, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Greatest, Least

from ..models import PurchaseOrderLine, ProductionOutputLine, ProductionFeedingLine, SalesRequestLine, OutsourcedOrderLine
from ...operations.models import InboundOrderLine, OutboundOrderLine, PurchaseReturnLine

DECIMAL = DecimalField(max_digits=50, decimal_places=6)


SPECS = {
    'purchase':(PurchaseOrderLine,'purchase_order_id','ordered_quantity','historical_received_quantity',InboundOrderLine,'purchase_order_line_id'),
    'production':(ProductionOutputLine,'production_task_id','planned_quantity','historical_qualified_received_quantity',InboundOrderLine,'production_output_line_id'),
    'feeding':(ProductionFeedingLine,'production_task_id','planned_quantity',None,OutboundOrderLine,'production_feeding_line_id'),
    'sales':(SalesRequestLine,'sales_request_id','requested_quantity',None,OutboundOrderLine,'sales_request_line_id'),
    'outsourced':(OutsourcedOrderLine,'outsourced_order_id','ordered_quantity',None,InboundOrderLine,'outsourced_order_line_id'),
}


def line_facts(kind, ids):
    model,parent,planned,baseline,execution,relation=SPECS[kind]
    incoming=execution is InboundOrderLine
    document='inbound_order' if incoming else 'outbound_order'
    actual='actual_quantity' if incoming else 'quantity'
    executions=execution.objects.filter(**{relation:OuterRef('pk')}).order_by()
    if kind=='sales':
        executions=executions.exclude(outbound_order__stock_posted=False,
            outbound_order__sales_delivery_push__source_valid=False)
    quantity=Case(When(inbound_order__workflow_version__gte=2,then=F('accepted_quantity')),
        default=F(actual),output_field=DECIMAL) if kind=='purchase' else F(actual)
    posted=Case(When(**{document+'__stock_posted':True},then=quantity),default=Value(0),output_field=DECIMAL)
    def total(query, expression, group=relation):
        values=query.values(group).annotate(value=Sum(expression)).values('value')
        return Coalesce(Subquery(values,output_field=DECIMAL),Value(0),output_field=DECIMAL)
    rows=model.objects.filter(**{parent+'__in':ids}).annotate(_registered=total(executions,F(actual)),
        _posted=total(executions,posted))
    rows=rows.annotate(_pending=F('_registered')-F('_posted'))
    if kind=='purchase':
        returned=PurchaseReturnLine.objects.filter(original_inbound_line__purchase_order_line_id=OuterRef('pk'),
            purchase_return__status='已退回').order_by()
        group='original_inbound_line__purchase_order_line_id'
        rows=rows.annotate(_returned=total(returned.exclude(purchase_return__return_type='未入库不合格'),F('quantity'),group),
            _rejected=total(returned.filter(purchase_return__return_type='未入库不合格'),F('quantity'),group))
        rows=rows.annotate(_received=F('_posted')-F('_returned')+F(baseline),_reserved=F('_pending')-F('_rejected'))
    else:
        rows=rows.annotate(_received=F('_posted')+(F(baseline) if baseline else Value(0)),_reserved=F('_pending'))
    cap = Least(F(planned), Coalesce(F('qualified_output_quantity'), F(planned))) if kind == 'production' else F(planned)
    return rows.annotate(_remaining=Greatest(cap-F('_received')-F('_reserved'),Value(0),output_field=DECIMAL))


def source_totals(kind, ids):
    _,parent,planned,_,_,_=SPECS[kind]
    rows=line_facts(kind,ids).order_by().values(parent).annotate(
        lines=Count('pk'),complete=Count('pk',filter=Q(_received__gte=F(planned))),
        received=Sum('_received'),pending=Max('_reserved'),remaining=Max('_remaining'))
    return {row[parent]:row for row in rows}


def progress_status(kind, facts):
    if kind=='sales':
        if facts.get('lines') and facts['complete']==facts['lines']:return '全部出库'
        if facts.get('received',0)>0:return '部分出库'
        return None
    if kind=='production' and facts.get('lines') and facts['complete']==facts['lines']:return '已完成'
    if facts.get('lines') and facts['complete']==facts['lines']:return '已完成'
    if facts.get('pending',0)>0:return '待完成入库' if kind=='production' or facts.get('remaining',0)<=0 else '部分收货'
    if facts.get('received',0)>0:return '部分入库' if kind=='production' else '部分收货'
    return '待入库' if kind=='production' else '待收货'
