"""Request-local prefetches; no cached business facts survive a refresh."""
from django.db.models import Prefetch
from ...operations.models import InboundOrderLine, OutboundOrderLine, PurchaseReturnLine


def ordered_related(instance, name, *ordering):
    manager = getattr(instance, name)
    if name in getattr(instance, '_prefetched_objects_cache', {}):
        return manager.all()
    return manager.order_by(*ordering)


def source_read_queryset(query):
    from .admission import with_admission_facts
    query = with_admission_facts(query)
    name = query.model._meta.model_name
    from ...master_data.models import MaterialCompanyProfile
    profiles = Prefetch('material__company_profiles',
        queryset=MaterialCompanyProfile.objects.select_related('default_warehouse'), to_attr='_read_company_profiles')
    specs = {
        'purchaseorder': [('lines', 'purchase_order_line', InboundOrderLine)],
        'productiontask': [('output_lines', 'production_output_line', InboundOrderLine),
                           ('feeding_lines', 'production_feeding_line', OutboundOrderLine)],
        'salesrequest': [('lines', 'sales_request_line', OutboundOrderLine)],
        'outsourcedorder': [('lines', 'outsourced_order_line', InboundOrderLine)],
    }
    query = query.select_related('company')
    for relation, source_field, execution_model in specs.get(name, []):
        field = execution_model._meta.get_field(source_field)
        parent = 'inbound_order' if execution_model is InboundOrderLine else 'outbound_order'
        executions = execution_model.objects.select_related(parent)
        if name == 'salesrequest':
            executions = executions.select_related('outbound_order__sales_delivery_push')
        if name == 'purchaseorder':
            executions = executions.prefetch_related(Prefetch('purchase_return_lines',
                queryset=PurchaseReturnLine.objects.filter(purchase_return__status='已退回').select_related('purchase_return'),
                to_attr='_progress_returns'))
        line_model = field.related_model
        # Prefetch attaches each line's source parent, including its company.
        lines = line_model.objects.select_related('material').order_by('line_no', 'pk').prefetch_related(
            Prefetch(field.remote_field.related_name, queryset=executions, to_attr='_progress_executions'), profiles)
        query = query.prefetch_related(Prefetch(relation, queryset=lines))
    if name == 'purchaseorder':
        query = query.prefetch_related('warehouse_scopes')
    elif name == 'salesrequest':
        from ..models import SalesDeliveryPush
        pushes = SalesDeliveryPush.objects.select_related('company', 'outbound_order').order_by('pushed_at', 'pk').prefetch_related('lines__delivery_push__company')
        query = query.prefetch_related('approvals', Prefetch('delivery_pushes', queryset=pushes))
    elif name == 'outsourcedorder':
        from ..models import OutsourcedFeedingLine
        query = query.prefetch_related(Prefetch('feeding_lines', queryset=OutsourcedFeedingLine.objects.select_related('material').order_by('pk')))
    return query


class SourceReadQueryMixin:
    def get_queryset(self):
        from .admission import visible_sources
        query = visible_sources(super().get_queryset(), self.request.query_params.get('direction'))
        return source_read_queryset(query)

    def get_object(self):
        from ...application.errors import DomainError
        from .admission import visible_sources
        query = visible_sources(super().get_queryset(), self.request.query_params.get('direction'))
        instance = source_read_queryset(query).filter(pk=self.kwargs['pk']).first()
        if instance is None:
            raise DomainError('来源不存在或尚未交接仓库', code='NOT_FOUND', status_code=404)
        return instance
