"""Stage-specific work identities, separate from posted movement records."""
from decimal import Decimal
from django.db.models import Q
from ...companies.scope import scope_queryset
from ...application.batch_outbound.catalog import candidate_model, record_kind
from ...application.errors import DomainError
from ...source_documents.eligibility import source_issue
from ...source_documents.selectors.admission import visible_sources
from ...source_documents.selectors.progress import line_progress
from ...source_documents.serializers import ProductionTaskSerializer
from ..serializers import OutboundOrderSerializer, ProductionRequisitionSerializer, TransferOrderSerializer
from ...application.workflow import workflow_actions, workflow_disabled_reason

SERIALIZERS = {'production': ProductionTaskSerializer, 'outbound': OutboundOrderSerializer,
               'requisition': ProductionRequisitionSerializer, 'transfer': TransferOrderSerializer}
STATES = {'sales': {'approve': ('待审核',), 'prepare': ('待出库',), 'post': ('待出库',), 'archive': ('已出库',)},
          'other': {'approve': ('待审核',), 'post': ('待拣货',), 'archive': ('已出库',)},
          'production': {'save': ('草稿', '待补领'), 'prepare': ('草稿', '待补领'),
                         'post': ('待实领',), 'defer': ('草稿', '待补领', '待实领'), 'reopen': ('待实领',)},
          'transfer': {'approve': ('待审核',), 'prepare': ('待备货',), 'dispatch': ('待发出', '待审核'),
                       'arrive': ('运输中',), 'receive': ('待接收确认', '运输中')}}


def candidate_query(params):
    kind, stage = params['type'], params['stage']
    query = scope_queryset(candidate_model(kind, stage).objects.all(), params.get('companyId'))
    if kind == 'transfer' and params.get('companyId') not in (None, '', 'all'):
        path = 'to_warehouse__company_id' if stage in ('arrive', 'receive') else 'company_id'
        query = query.filter(**{path: params['companyId']})
    for parameter in ('ids', 'sourceIds'):
        if not params.get(parameter):
            continue
        try:
            ids = [int(value) for value in params[parameter].split(',')]
            if not ids or len(ids) > 200 or any(not 0 < value < 2**63 for value in ids):
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise DomainError('候选单据 ID 无效', code='INVALID_ID') from None
        field = ('sales_request_id' if kind == 'sales' else 'production_task_id'
                 if kind == 'production' and stage != 'create' else 'pk') if parameter == 'sourceIds' else 'pk'
        query = query.filter(**{field + '__in': ids})
    if stage == 'create' and kind != 'production':
        return query.none()
    if kind == 'sales':
        query = query.filter(sales_delivery_push__isnull=False)
    if kind == 'other':
        query = query.filter(outbound_type='其他出库', sales_request__isnull=True,
                             production_task__isnull=True, transfer_order__isnull=True, outsourced_receipt__isnull=True)
    source = kind == 'production' and stage == 'create'
    if source:
        query = visible_sources(query, 'outbound')
    else:
        query = query.filter(status__in=STATES[kind][stage])
        if params.get('status'):
            query = query.filter(status=params['status'])
    number, day = ('task_no', 'task_date') if source else (
        ('requisition_no', 'requisition_date') if kind == 'production' else
        ('document_no', 'planned_date') if kind == 'transfer' else ('document_no', 'document_date'))
    if params.get('q'):
        text = params['q'].strip()
        if source:
            paths = (number, 'workshop_name', 'feeding_lines__material__code', 'feeding_lines__material__name')
        elif kind == 'production':
            paths = (number, 'production_task__task_no', 'lines__feeding_line__material__code', 'lines__feeding_line__material__name')
        else:
            paths = (number, 'lines__material_code', 'lines__material_name') + (
                ('source_display', 'target_name') if kind in ('sales', 'other') else ('from_warehouse__name', 'to_warehouse__name'))
            if kind=='transfer':paths+=('lines__to_material_code','lines__to_material_name','company__name','to_warehouse__company__name')
        condition = Q()
        for path in paths:
            condition |= Q(**{path + '__icontains': text})
        query = query.filter(condition)
    if params.get('warehouseId') and not source:
        path = ('to_warehouse_id' if stage in ('arrive', 'receive') else 'from_warehouse_id') if kind == 'transfer' else 'warehouse_id'
        query = query.filter(**{path: params['warehouseId']})
    for key, operator in (('dateStart', '__gte'), ('dateEnd', '__lte')):
        if params.get(key):
            query = query.filter(**{day + operator: params[key]})
    return query.select_related('company').order_by('-' + day, '-pk').distinct()


def candidate_rows(documents, params, request):
    kind, stage = params['type'], params['stage']
    resource_kind = record_kind(kind, stage)
    rows = []
    for document in documents:
        record = dict(SERIALIZERS[resource_kind](document, context={'request': request}).data)
        if resource_kind == 'production':
            lines = record['feedingLines']
            issue = source_issue(document, 'outbound')
            reason = issue[1] if issue else ''
            if not reason and not any(Decimal(line['progress']['remaining']) > 0 for line in lines):
                reason = '投料已无剩余需求，请查看领料历史'
        else:
            lines = record['lines']
            reason = workflow_disabled_reason(document)
            if stage not in workflow_actions(document) and not reason:
                reason = '当前单据尚不符合本阶段条件，请先完成前一步'
            if resource_kind == 'requisition':
                source_lines = {str(line.pk): line.feeding_line for line in document.lines.select_related('feeding_line')}
                for line in lines:
                    feeding = source_lines[line['id']]
                    line.update(materialId=str(feeding.material_id), materialCode=feeding.material_code,
                                materialName=feeding.material_name, specification=feeding.specification, unit=feeding.unit,
                                remainingQuantity=line_progress('production_feeding', feeding.pk)['remaining'])
        if params.get('companyId') in (None, '', 'all'):
            reason = '全部公司仅供查看，请先选择具体公司再办理'
        elif document.company.status != '启用':
            reason = '所属公司已停用，不能办理业务'
        if kind == 'transfer':
            from ..transfer_scope import action_reason
            reason = action_reason(document, params.get('companyId'), stage) or reason
        rows.append({'id': str(document.pk), 'recordKey': resource_kind + ':' + str(document.pk),
                     'recordType': resource_kind, 'companyId': str(document.company_id),
                     'sourceId': str(getattr(document, 'production_task_id', None) or getattr(document, 'sales_request_id', None) or document.pk),
                     'number': record.get('documentNo') or record.get('requisitionNo') or record.get('taskNo'),
                     'status': record.get('status', '待领料'), 'version': record.get('revision') if resource_kind == 'requisition' else record['version'],
                     'canWork': not bool(reason), 'disabledReason': reason, 'record': record})
    return rows
