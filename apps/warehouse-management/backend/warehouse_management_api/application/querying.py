"""Shared company-scoped model search, independent of HTTP rendering."""
from django.db import models
from django.db.models import Q
from ..companies.scope import scope_queryset
from ..application.errors import DomainError


def search_queryset(queryset, params):
    queryset = scope_queryset(queryset, params.get('companyId'))
    from ..master_data.categories.tree import filter_categories
    if queryset.model._meta.model_name == 'material':
        if params.get('usableOnly'):
            from ..master_data.catalog_sync.readiness import usable_condition
            queryset = queryset.filter(usable_condition())
        queryset = filter_categories(queryset, params)
        if params.get('category') not in (None, '', 'all'):
            queryset = queryset.filter(Q(category_node__name=params['category']) | Q(category_node__isnull=True, category=params['category']))
    elif any(field.name == 'material' for field in queryset.model._meta.fields):
        queryset = filter_categories(queryset, params, material_path='material')
    if params.get('barcode'):
        from .barcode_reads import barcode_query
        queryset=barcode_query(queryset,params['barcode'])
    if params.get('ids'):
        try:
            ids=[int(value) for value in str(params['ids']).split(',')]
            if len(ids)>200 or any(value<1 or value>=2**63 for value in ids):raise ValueError()
        except (TypeError,ValueError):raise DomainError('记录 ID 列表无效',code='INVALID_FILTER') from None
        queryset=queryset.filter(pk__in=ids)
    keyword = str(params.get('keyword', params.get('q', ''))).strip()
    if keyword:
        condition = Q()
        for field in queryset.model._meta.fields:
            if isinstance(field, (models.CharField, models.TextField)) and field.name not in ('created_by_id', 'source_document_id'):
                condition |= Q(**{field.name + '__icontains': keyword})
        queryset = queryset.filter(condition)
    fields = {field.attname for field in queryset.model._meta.fields}
    for key, field in {'warehouseId': 'warehouse_id', 'materialId': 'material_id', 'lotId': 'lot_id', 'locationId': 'location_id', 'status': 'status'}.items():
        if params.get(key) not in (None, '', 'all') and field in fields:
            value = params[key]
            if key != 'status':
                try:
                    value = int(value)
                    if not 0 < value < 2 ** 63:
                        raise ValueError()
                except (ValueError, TypeError):
                    raise DomainError('查询 ID 格式错误', code='INVALID_FILTER') from None
            queryset = queryset.filter(**{field: value})
    from .list_filters import apply_list_filters, order_list
    return order_list(apply_list_filters(queryset, params), params.get('sort'))
