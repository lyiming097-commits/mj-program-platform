"""SQL admission/history facts, evaluated before paging, candidates and totals."""
from django.db.models import BooleanField, Case, Exists, OuterRef, Q, Value, When

from ..eligibility import RELEASED_STATUSES, WITHHELD_PRODUCTION_STATUSES


def source_directions(model):
    return {
        'purchaseorder': ('inbound',), 'outsourcedorder': ('inbound',),
        'productiontask': ('inbound', 'outbound'), 'salesrequest': ('outbound',),
    }.get(model._meta.model_name, ())


def with_admission_facts(query):
    from ...operations.models import InboundOrder, OutboundOrder, ProductionRequisition
    from ..models import PurchaseOrderLine, ProductionOutputLine, SalesDeliveryPush, SalesRequestApproval

    kind = query.model._meta.model_name
    directions = source_directions(query.model)
    if not directions:
        return query
    admitted = Q(source_valid=True)
    if kind in ('purchaseorder', 'outsourcedorder'):
        admitted &= Q(source_approval_flag=True) & (Q(source_closed_flag=False) | Q(source_closed_flag__isnull=True))
    elif kind == 'productiontask':
        admitted &= Q(closed_date__isnull=True) & ~Q(source_document_status__in=WITHHELD_PRODUCTION_STATUSES)
        admitted &= Q(released_date__isnull=False) | Q(source_document_status__in=RELEASED_STATUSES)
    elif kind == 'salesrequest':
        pushes = SalesDeliveryPush.objects.filter(sales_request_id=OuterRef('pk'), source_valid=True, source_revision=OuterRef('revision'))
        query = query.annotate(
            _warehouse_sales_approved=Exists(SalesRequestApproval.objects.filter(sales_request_id=OuterRef('pk'), revision=OuterRef('revision'), status='已通过')),
            _warehouse_current_push=Exists(pushes),
            _warehouse_pending_push=Exists(pushes.filter(outbound_order__stock_posted=False)),
        )
        admitted &= Q(current_approval_status='已通过', _warehouse_sales_approved=True, _warehouse_current_push=True)
    query = query.annotate(_warehouse_admitted=Case(When(admitted, then=Value(True)), default=Value(False), output_field=BooleanField()))
    relation = {'purchaseorder': 'purchase_order', 'productiontask': 'production_task',
                'outsourcedorder': 'outsourced_order', 'salesrequest': 'sales_request'}[kind]
    facts = {}
    for direction in directions:
        documents = InboundOrder if direction == 'inbound' else OutboundOrder
        history = Exists(documents.objects.filter(**{relation+'_id': OuterRef('pk')}))
        if kind == 'purchaseorder':
            history |= Exists(PurchaseOrderLine.objects.filter(purchase_order_id=OuterRef('pk'), historical_received_quantity__gt=0))
        elif kind == 'productiontask':
            if direction == 'inbound':
                history |= Exists(ProductionOutputLine.objects.filter(production_task_id=OuterRef('pk'), historical_qualified_received_quantity__gt=0))
            else:
                history |= Exists(ProductionRequisition.objects.filter(production_task_id=OuterRef('pk')))
        elif kind == 'salesrequest':
            # Even a withdrawn delivery is a warehouse handoff worth retaining.
            history |= Exists(SalesDeliveryPush.objects.filter(sales_request_id=OuterRef('pk')))
        facts['_warehouse_history_'+direction] = history
    return query.annotate(**facts)


def visible_sources(query, direction=None):
    from ...application.errors import DomainError
    if direction not in (None, '', 'inbound', 'outbound'):
        raise DomainError('出入库方向无效', code='INVALID_FILTER')
    query = with_admission_facts(query)
    directions = source_directions(query.model)
    if not directions:
        return query
    if direction and direction not in directions:
        return query.none()
    # Visibility retains warehouse history; eligibility independently blocks work.
    visible = Q(_warehouse_admitted=True)
    for value in ((direction,) if direction else directions):
        visible |= Q(**{'_warehouse_history_'+value: True})
    return query.filter(visible)
