"""Merged lists paginate compact identities; only the page loads full documents."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Q, Sum, Min, Count, F, Value
from django.db.models.functions import Concat

from ...application.errors import DomainError
from ...application.paged_reads import query_filters, sort_identities
from ...companies.scope import scope_queryset
from ...source_documents.models import PurchaseOrder, ProductionTask, SalesRequest, OutsourcedOrder
from ...source_documents.selectors.paged_progress import source_totals, progress_status, line_facts, SPECS
from ..models import InboundOrder, OutboundOrder, TransferOrder


@dataclass(frozen=True)
class Group:
    model: type
    resource: str
    source_type: str
    number: str
    date: str
    party: str
    owner: str
    lines: str = 'lines'
    progress: str = ''


PURCHASE=Group(PurchaseOrder,'purchaseOrders','purchase','document_no','order_date','supplier_name','buyer_name',progress='purchase')
PRODUCTION=Group(ProductionTask,'productionTasks','production','task_no','task_date','workshop_name','owner_name','output_lines','production')
SALES=Group(SalesRequest,'salesRequests','sales','request_no','request_date','customer_name','applicant_name',progress='sales')
OUTSOURCED=Group(OutsourcedOrder,'outsourcedOrders','outsourced','document_no','order_date','supplier_name','owner_name',progress='outsourced')
INBOUND=Group(InboundOrder,'inbound','other','document_no','document_date','party_name','owner_name')
OUTBOUND=Group(OutboundOrder,'outbound','other','document_no','document_date','target_name','owner_name')
TRANSFER=Group(TransferOrder,'transfers','transfer','document_no','planned_date','to_warehouse__name','owner_name')
TRANSFER_IN=Group(TransferOrder,'transfers','transfer','document_no','planned_date','from_warehouse__name','owner_name')


def groups_for(direction, records):
    if records:return [INBOUND,TRANSFER_IN] if direction=='inbound' else [OUTBOUND,TRANSFER]
    return [PURCHASE,OUTSOURCED,PRODUCTION,INBOUND] if direction=='inbound' else [SALES,
        Group(ProductionTask,'productionTasks','production','task_no','task_date','workshop_name','owner_name','feeding_lines','feeding'),TRANSFER,OUTBOUND]


def base_query(group, company, records, tab):
    query=scope_queryset(group.model.objects.all(),company)
    if group is TRANSFER_IN:
        query=group.model.objects.filter(received=True).exclude(company_id=F('to_warehouse__company_id'))
        if company not in (None,'','all'):query=query.filter(to_warehouse__company_id=company)
    elif group is TRANSFER and records and company not in (None,'','all'):
        query=query.filter(company_id=company)
    from ..finance_reads import annotate_review
    query = annotate_review(query)
    if not records and group.progress:
        from ...source_documents.selectors.admission import visible_sources
        query=visible_sources(query, 'outbound' if group.progress in ('feeding','sales') else 'inbound')
    if group is TRANSFER and records:query=query.filter(dispatched=True)
    if group is OUTBOUND and records:query=query.filter(transfer_order_id__isnull=True)
    if not records and group.resource in ('inbound','outbound'):
        keys=['production_task_id']+(['purchase_order_id','outsourced_order_id'] if group is INBOUND else ['sales_request_id','transfer_order_id'])
        query=query.filter(**{key+'__isnull':True for key in keys})
    if tab not in ('all',group.source_type) and not records:return query.none()
    if not records and tab=='all' and group.source_type=='other':return query.none()
    if records and tab!='all':
        if group in (TRANSFER,TRANSFER_IN):return query if tab=='transfer' else query.none()
        mapping={'purchase':'purchase_order_id','production':'production_task_id','outsourced':'outsourced_order_id','sales':'sales_request_id','transfer':'transfer_order_id'}
        fields={field.attname for field in group.model._meta.fields}
        if tab=='other':query=query.filter(**{field+'__isnull':True for field in mapping.values() if field in fields})
        elif mapping.get(tab) in fields:query=query.filter(**{mapping[tab]+'__isnull':False})
        else:return query.none()
    return query


def filter_query(query, group, filters):
    fields={field.name for field in group.model._meta.fields}
    line=group.lines+'__'
    all_conditions = Q()
    from .screenshot_fields import screenshot_path, screenshot_condition
    entries = filters.items() if isinstance(filters, dict) else filters
    for key,value in entries:
        if value in (None,'','all') or key=='status':continue
        if group is TRANSFER_IN and key=='recordType':
            if value!='调拨入库':return query.none()
            continue
        if group in (TRANSFER,TRANSFER_IN) and key=='stockPosted':
            all_conditions &= Q(**{'received' if group is TRANSFER_IN else 'dispatched':str(value).lower() in ('true','1')})
            continue
        incoming_paths={'warehouse':['to_warehouse_id'],'location':[line+'to_location__code'],
            'code':[line+'to_material_code'],'name':[line+'to_material_name'],'spec':[line+'to_specification'],
            'unit':[line+'to_unit'],'material':[line+'to_material_code',line+'to_material_name',line+'to_specification'],
            'recordType':['transfer_type']}
        snapshot = None if group is TRANSFER_IN and key in incoming_paths else screenshot_path(group, key)
        if snapshot is not None:
            path, field = snapshot
            if not path:
                return query.none()
            all_conditions &= screenshot_condition(path, field, value)
            continue
        condition=Q()
        if key=='recordType' and group.progress:
            label={'purchase':'采购入库','outsourced':'委外入库','production':'生产完工入库','feeding':'生产领料','sales':'销售出库'}[group.progress]
            if value!=label:return query.none()
            continue
        if key=='search':
            query=query.filter(Q(**{group.number+'__icontains':value})|Q(**{group.party+'__icontains':value}));continue
        if key in ('dateStart','dateEnd'):
            from datetime import date
            try: date.fromisoformat(str(value))
            except ValueError:raise DomainError('日期格式错误',code='INVALID_FILTER') from None
            query=query.filter(**{group.date+('__gte' if key=='dateStart' else '__lte'):value});continue
        if key=='id':
            query=query.annotate(_document_barcode=Concat(Value('DOC-'),F('company__code'),Value('-'),F(group.number)))
        paths={'id':[group.number,'_document_barcode']+(['source_display'] if 'source_display' in fields else []), 'source':['source_display'] if 'source_display' in fields else [group.number],
            'party':[group.party],'owner':[group.owner],
            'material':[line+'material_code',line+'material_name',line+'specification'],
            'code':[line+'material_code'],'name':[line+'material_name'],'spec':[line+'specification'],'unit':[line+'unit'],
            'warehouse':['warehouse_id'] if 'warehouse' in fields else ['from_warehouse_id'] if 'from_warehouse' in fields else [],
            'location':[line+('from_location__code' if group is TRANSFER else 'location__code')] if not group.progress else [],
            'quantity':[line+(SPECS[group.progress][2] if group.progress else 'actual_quantity' if group is INBOUND else 'quantity')],
            'recordType':['inbound_type'] if group is INBOUND else ['outbound_type'] if group is OUTBOUND else ['transfer_type'] if group is TRANSFER else [],
            'requisitionId':['production_requisition_id'] if group is OUTBOUND else [],
            'stockPosted':['stock_posted'] if 'stock_posted' in fields else [],
        }.get(key)
        if group is TRANSFER_IN:
            paths=incoming_paths.get(key,paths)
        if key=='warehouse' and group is PURCHASE:paths=['warehouse_scopes__warehouse_id']
        if key=='warehouse' and not str(value).isdigit():
            paths=[path.removesuffix('_id')+'__name' for path in paths]
        if key=='itemCount':
            query=query.annotate(_item_count=Count(group.lines,distinct=True));paths=['_item_count']
        if paths is None:
            import re
            field=re.sub(r'(?<!^)(?=[A-Z])','_',key).lower()
            if field not in fields:raise DomainError('不支持的筛选字段：'+key,code='INVALID_FILTER')
            paths=[field]
        if not paths:return query.none()
        for path in paths:
            exact=path.endswith('_id') or key in ('recordType','stockPosted')
            if path.endswith('_id'):
                try:
                    value=int(value)
                    if not 0<value<2**63:raise ValueError()
                except (TypeError,ValueError):raise DomainError('筛选 ID 格式错误',code='INVALID_FILTER') from None
            condition|=Q(**{path+('' if exact else '__icontains'):value})
        all_conditions &= condition
    return query.filter(all_conditions).distinct()


def list_identities(params, records=False):
    direction=params.get('direction','inbound')
    if direction not in ('inbound','outbound'):raise DomainError('出入库方向无效',code='INVALID_FILTER')
    tab=params.get('sourceType','all')
    if tab not in ('all','purchase','production','outsourced','sales','transfer','other'):raise DomainError('业务类型无效',code='INVALID_FILTER')
    filters=query_filters(params.get('filters'))
    if filters.get('dateStart') and filters.get('dateEnd') and filters['dateStart']>filters['dateEnd']:
        raise DomainError('开始日期不能晚于结束日期',code='INVALID_FILTER')
    from ...configuration.models import MovementListField
    configs=scope_queryset(MovementListField.objects.filter(enabled=True),params.get('companyId')) if params.get('companyId') not in (None,'','all') else MovementListField.objects.none()
    configured_filters=[]
    for field in configs:
        if field.field_key in filters and field.field_key not in ('id','dateStart','dateEnd','status','party','owner','warehouse','location','material','code','name','spec','unit','quantity','source','recordType'):
            configured_filters.append({field.source_key or 'id':filters.pop(field.field_key)})
    filter_sets=[filters,*configured_filters]
    identities=[]
    queries={}
    sort = params.get('sort', 'date-desc')
    sort_field, _, sort_direction = sort.rpartition('-')
    from .screenshot_fields import screenshot_path
    extra_sort = sort_field not in ('number', 'date', 'postedAt', 'status', 'source', 'party', 'owner')
    if sort_direction not in ('asc', 'desc'):
        raise DomainError('排序条件无效', code='INVALID_SORT')
    for group in groups_for(direction,records):
        query=base_query(group,params.get('companyId'),records,tab)
        query=filter_query(query,group,[(key,value) for conditions in filter_sets for key,value in conditions.items()])
        if params.get('sourceId'):
            try:
                source_id=int(params['sourceId'])
                if not 0<source_id<2**63:raise ValueError()
            except (ValueError,TypeError):raise DomainError('来源 ID 格式错误',code='INVALID_FILTER') from None
            source_fields={'purchase':'purchase_order_id','production':'production_task_id','outsourced':'outsourced_order_id','sales':'sales_request_id'}
            field=source_fields.get(tab)
            if records and field and field in {f.attname for f in group.model._meta.fields}:query=query.filter(**{field:source_id})
            elif records and tab=='transfer' and group in (TRANSFER,TRANSFER_IN):query=query.filter(pk=source_id)
            elif records and tab=='other':query=query.filter(pk=source_id)
            else:query=query.none()
        queries[group]=query
        columns=['pk',group.number,group.date,group.party,group.owner]
        if extra_sort:
            snapshot = screenshot_path(group, sort_field)
            if snapshot is None:
                raise DomainError('不支持的排序字段：' + sort_field, code='INVALID_SORT')
            path, _ = snapshot
            if path:
                query = query.annotate(_screenshot_sort=Min(path) if '__' in path else F(path))
                columns.append('_screenshot_sort')
        fields={field.name for field in group.model._meta.fields}
        columns += [field for field in ('source_valid','source_closed_flag','closed_date','source_display') if field in fields]
        if group is INBOUND:query=query.annotate(_posted_at=Min('lines__inventory_ledger_entries_inbound_order_line_id__occurred_at'));columns+=['_posted_at']
        if group in (TRANSFER,TRANSFER_IN):
            path='lines__inventory_ledger_entries_transfer_order_line_id__'
            query=query.annotate(_posted_at=Min(path+'occurred_at',filter=Q(**{path+'movement_type':'transfer_in' if group is TRANSFER_IN else 'transfer_out'})))
            columns+=['_posted_at']
        if not group.progress:columns+=['status']
        facts=source_totals(group.progress,query.values('pk')) if group.progress and group.progress!='feeding' else {}
        for row in query.order_by().values(*columns):
            status=row.get('status','')
            if group.progress=='feeding':
                status=''  # Filled from bulk requisition facts below.
            elif group.progress:status=progress_status(group.progress,facts.get(row['pk'],{}))
            # Only source documents derive a stage from upstream validity.
            # Manual and actual documents retain their own workflow status.
            if group.progress and row.get('source_valid') is False:status='来源失效'
            elif group.progress and (row.get('source_closed_flag') or row.get('closed_date')):status='已结案'
            if records and group is TRANSFER:status='已出库'
            if records and group is TRANSFER_IN:status='已完成'
            identities.append({'id':row['pk'],'recordKey':('transfer-in' if group is TRANSFER_IN else group.resource)+':'+str(row['pk']),
                'number':row[group.number],'date':str(row[group.date] or ''),'party':row[group.party],
                'owner':row[group.owner],'source':row.get('source_display',row[group.number]),'postedAt':str(row.get('_posted_at') or ''),'status':status,'group':group,
                **({sort_field:row.get('_screenshot_sort')} if extra_sort else {})})
    # Sales push and production requisition state are bulk facts, never row queries.
    from ..models import ProductionRequisition
    from ...source_documents.models import SalesDeliveryPush
    feeding={}
    for row in ProductionRequisition.objects.filter(production_task_id__in=[r['id'] for r in identities if r['group'].progress=='feeding']).exclude(status='已出库').order_by('pk').values('production_task_id','status'):
        feeding.setdefault(row['production_task_id'],row['status'])
    pushes=set(SalesDeliveryPush.objects.filter(sales_request_id__in=[r['id'] for r in identities if r['group'] is SALES],source_valid=True).exclude(outbound_order__status__in=['已出库','已完成']).values_list('sales_request_id',flat=True))
    defaults=dict(ProductionTask.objects.filter(pk__in=[r['id'] for r in identities if r['group'].progress=='feeding']).values_list('pk','source_requisition_status'))
    for row in identities:
        if row['group'].progress=='feeding' and row['status'] not in ('来源失效','已结案'):row['status']=feeding.get(row['id']) or defaults.get(row['id']) or '待领料'
        if row['group'] is SALES and not row['status']:row['status']='待办理' if row['id'] in pushes else '待销售下推'
    identities=[row for row in identities if all(not conditions.get('status') or row['status']==conditions['status'] for conditions in filter_sets)]
    return sort_identities(identities,sort,extra_fields=(sort_field,) if extra_sort else ()),queries


def list_summary(identities):
    grouped=defaultdict(list)
    for row in identities:grouped[row['group']].append(row['id'])
    totals=defaultdict(Decimal)
    for group,ids in grouped.items():
        if group.progress:
            model,parent,quantity,*_=SPECS[group.progress]
            query=model.objects.filter(**{parent+'__in':ids})
        else:
            relation=group.model._meta.get_field(group.lines)
            model=relation.related_model
            query=model.objects.filter(**{relation.field.name+'__in':ids})
            quantity='actual_quantity' if group is INBOUND else 'quantity'
        for row in query.order_by().values('unit').annotate(total=Sum(quantity)):
            totals[row['unit']]+=row['total'] or Decimal(0)
    return {'count':len(identities),'byUnit':[{'unit':unit,'quantity':format(value,'.6f')} for unit,value in sorted(totals.items())]}
