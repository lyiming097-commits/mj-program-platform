"""Translate ledger display fields to database predicates before pagination."""
from django.db.models import Q, F, Value, CharField
from django.db.models.functions import Cast, Concat
from ...application.errors import DomainError
from ...application.paged_reads import query_filters
from ..availability import available_expression


def filter_columns(query, filters):
    from .balances import value_expression
    from ...configuration.models import InventoryQueryField
    config = query_filters(filters.get('filters'))
    columns, custom = config.get('columns', {}), config.get('custom', {})
    if not isinstance(columns, dict) or not isinstance(custom, dict):
        raise DomainError('表头筛选格式错误', code='INVALID_FILTER')
    paths = {'code': ['material__code'], 'name': ['material__name'], 'spec': ['material__specification'],
        'category': ['material__category'], 'unit': ['material__unit'], 'warehouse': ['warehouse__name'], 'warehouseCode':['warehouse__code'],
        'location': ['location__code'], 'warehouseLocation': ['warehouse__name', 'location__code'],
        'batch': ['lot__batch_no'], 'status': ['display_status'], 'last': ['last_movement_at'],
        'unitCost': ['lot__unit_cost', 'material__unit'], 'onHand': ['on_hand_quantity'],
        'locked': ['locked_quantity'], 'available': ['available_value'],
        'amount': ['amount_value'], 'value': ['amount_value'], 'barcode': ['material_barcode', 'batch_barcode', 'lot__barcode']}
    query = query.annotate(available_value=available_expression(), amount_value=value_expression(),
        material_barcode=Concat(Value('MAT-'),F('material__code')),
        batch_barcode=Concat(Value('LOT-'),F('lot__company__code'),Value('-'),F('material__code'),Value('-'),F('lot__batch_no')))
    predicates = list(columns.items())
    if custom:
        configs = InventoryQueryField.objects.filter(enabled=True, field_key__in=custom)
        if filters.get('companyId') not in (None, '', 'all'): configs = configs.filter(company_id=filters['companyId'])
        mapping = dict(configs.values_list('field_key','source_key'))
        for key, value in custom.items():
            if value in (None, ''): continue
            source = mapping.get(key)
            if source not in paths: raise DomainError('自定义字段不支持筛选：'+key, code='INVALID_FILTER')
            predicates.append((source,value))
    for predicate_index,(key, value) in enumerate(predicates):
        if value in (None, '') or key == 'safety': continue
        if key == 'category':
            from ...master_data.categories.tree import category_name
            query = query.annotate(category_display_name=category_name('material')).filter(category_display_name__icontains=str(value).strip())
            continue
        if key == 'planningTrackingNo':
            from ..models import InventoryLedgerEntry
            query=query.filter(pk__in=InventoryLedgerEntry.objects.exclude(quantity_delta=0).filter(planning_tracking_no__icontains=str(value).strip()).values('balance_id'))
            continue
        if key not in paths: raise DomainError('表头筛选字段无效：'+key, code='INVALID_FILTER')
        condition = Q()
        for index, path in enumerate(paths[key]):
            alias = 'filter_text_' + str(predicate_index) + '_' + str(index)
            query = query.annotate(**{alias: Cast(F(path),CharField())})
            condition |= Q(**{alias+'__icontains':str(value).strip()})
        query = query.filter(condition)
    return query
