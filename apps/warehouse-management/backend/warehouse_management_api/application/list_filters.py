"""Server-side filters for existing document and master-data lists."""
from django.db.models import Q, F, Count, Sum
from .errors import DomainError
from .paged_reads import query_filters, sort_identities


def apply_list_filters(query, params):
    fields = {field.name for field in query.model._meta.fields}
    model = query.model._meta.model_name
    aliases = {'number': 'document_no', 'id': 'document_no', 'owner': 'owner_name',
        'scope': 'scope_description', 'fromWarehouse': 'from_warehouse_id',
        'toWarehouse': 'to_warehouse_id', 'warehouse': 'warehouse_id' if 'warehouse' in fields else 'from_warehouse_id',
        'returnType': 'return_type', 'party': 'purchase_order__supplier_name',
        'material': 'lines__original_inbound_line__material_name',
        'item': 'lines__material_name'}
    date = 'document_date' if 'document_date' in fields else 'planned_date' if 'planned_date' in fields else 'created_at'
    filters = query_filters(params.get('filters'))
    for key, value in filters.items():
        if value in (None, '', 'all'): continue
        if key in ('dateStart', 'dateEnd'):
            from datetime import date as date_type
            try: date_type.fromisoformat(str(value))
            except ValueError: raise DomainError('日期格式错误', code='INVALID_FILTER') from None
            query = query.filter(**{date + ('__gte' if key == 'dateStart' else '__lte'): value})
            continue
        if model == 'material' and key == 'category':
            from ..master_data.categories.tree import category_name
            query = query.annotate(category_display_name=category_name()).filter(category_display_name__icontains=value)
            continue
        path = aliases.get(key, key)
        if model == 'transferorder' and key == 'item':
            query = query.filter(Q(lines__material_code__icontains=value) | Q(lines__material_name__icontains=value) |
                                 Q(lines__to_material_code__icontains=value) | Q(lines__to_material_name__icontains=value))
            continue
        if model == 'purchasereturn' and key == 'material':
            query=query.filter(Q(lines__original_inbound_line__material_code__icontains=value)|Q(lines__original_inbound_line__material_name__icontains=value)|Q(lines__original_inbound_line__specification__icontains=value));continue
        if model == 'purchasereturn' and key == 'id':
            query = query.filter(Q(document_no__icontains=value) | Q(purchase_order__document_no__icontains=value) |
                Q(original_inbound__document_no__icontains=value)); continue
        if path.split('__')[0].removesuffix('_id') not in fields and path.split('__')[0] != 'lines':
            raise DomainError('不支持的筛选字段：' + key, code='INVALID_FILTER')
        if path.endswith('_id'):
            try: value = int(value)
            except (ValueError, TypeError): raise DomainError('查询 ID 格式错误', code='INVALID_FILTER') from None
        query = query.filter(**{path + ('' if path.endswith('_id') or key in ('status', 'returnType') else '__icontains'): value})
    if filters.get('dateStart') and filters.get('dateEnd') and filters['dateStart'] > filters['dateEnd']:
        raise DomainError('开始日期不能晚于结束日期', code='INVALID_FILTER')
    for key, field in (('purchaseOrderId', 'purchase_order'), ('originalInboundId', 'original_inbound'), ('productionTaskId','production_task'), ('lineId','lines__pk')):
        if params.get(key):
            if field != 'lines__pk' and field not in fields: raise DomainError('不支持的关联查询', code='INVALID_FILTER')
            try:
                ident=int(params[key])
                if not 0 < ident < 2**63:raise ValueError()
            except (ValueError,TypeError):raise DomainError('关联记录 ID 无效',code='INVALID_FILTER') from None
            query = query.filter(**{field if field=='lines__pk' else field + '_id': ident})
    query = query.distinct()
    return query


def order_list(query, sort):
    if not sort: return query.order_by('pk')
    fields = {field.name for field in query.model._meta.fields}
    mapping = {'date': 'document_date' if 'document_date' in fields else 'planned_date' if 'planned_date' in fields else 'created_at',
        'number': 'document_no' if 'document_no' in fields else 'code' if 'code' in fields else 'pk',
        'status': 'status', 'owner': 'owner_name'}
    key, _, direction = sort.rpartition('-')
    if key not in mapping or direction not in ('asc', 'desc'): raise DomainError('排序条件无效', code='INVALID_SORT')
    field = mapping[key]
    if query.model._meta.model_name == 'inventorybalance' and key == 'status' and 'display_status' in query.query.annotations:
        field = 'display_status'
        fields.add(field)
    if field != 'pk' and field not in fields: raise DomainError('排序字段无效', code='INVALID_SORT')
    # Only compact scalar keys are materialized for natural document ordering.
    if key in ('number', 'status'):
        identities = [{'id': row['pk'], 'recordKey': str(row['pk']), key: row[field]} for row in query.order_by().values('pk', field)]
        from django.db.models import Case, When, IntegerField
        ids = sort_identities(identities, sort)
        return query.order_by(Case(*[When(pk=row['id'], then=index) for index, row in enumerate(ids)], output_field=IntegerField()), 'pk')
    return query.order_by((F(field).desc(nulls_last=True) if direction == 'desc' else F(field).asc(nulls_last=True)), 'pk')


def list_summary(query):
    fields = {field.name for field in query.model._meta.fields}
    result = {'count': query.count()}
    if 'company' in fields:result['companyIds']=[str(value) for value in query.order_by().values_list('company_id',flat=True).distinct()]
    if 'status' in fields:
        result['statuses'] = {row['status']: row['count'] for row in query.order_by().values('status').annotate(count=Count('pk'))}
    if 'difference_quantity' in fields:
        result['differences'] = query.exclude(status='已完成').exclude(difference_quantity=0).count()
    model=query.model._meta.model_name
    if model=='warehouselocation':
        result.update(query.aggregate(activeCount=Count('pk',filter=~Q(status='停用')),
            smartCount=Count('pk',filter=~Q(smart_features__in=['','无'])),occupiedTotal=Sum('occupied')))
    if model in ('transferorder','inventorycount','purchasereturn'):
        relation=query.model._meta.get_field('lines')
        lines=relation.related_model.objects.filter(**{relation.field.name+'__in':query.values('pk')})
        unit='original_inbound_line__unit' if model=='purchasereturn' else 'material__unit' if model=='inventorycount' else 'unit'
        quantity='difference_quantity' if model=='inventorycount' else 'quantity'
        result['byUnit']=[{'unit':row[unit],'quantity':format(row['unit_total'] or 0,'.6f')} for row in lines.order_by().values(unit).annotate(unit_total=Sum(quantity)).order_by(unit)]
    return result
