from collections import defaultdict
from decimal import Decimal

from django.db.models import Q, F, Sum, Count, DecimalField, ExpressionWrapper, Prefetch, CharField, Value
from django.db.models.functions import Cast, Concat, Round
from django.utils import timezone

from warehouse_management_api.inventory.models import InventoryBalance, InventoryLedgerEntry
from warehouse_management_api.master_data.models import MaterialTreeRelation
from ...application.projections import record_values
from ...application.contracts import parse_quantity
from ...application.inventory_costs import inventory_value
from ...application.errors import DomainError
from ..availability import available_quantity, available_expression

ALLOWED={"companyId","page","pageSize","q","keyword","warehouseId","materialId","lotId","locationId","status","category","batch","productId","minAvailable","maxAvailable","lastMovementDays","filters","sort","barcode","ids"}
ALLOWED.update({'categoryId', 'includeDescendants', 'uncategorized'})
ALLOWED.add('usableOnly')


def balance_queryset(filters):
    if set(filters)-ALLOWED:
        raise DomainError("库存查询包含未知条件",code="INVALID_FILTER")
    query=InventoryBalance.objects.select_related(
        "material",
        "material__category_node",
        "material__catalog_binding",
        "lot",
        "lot__company",
        "warehouse",
        "warehouse__company",
        "location",
    ).prefetch_related(Prefetch('inventory_ledger_entries_balance_id',queryset=InventoryLedgerEntry.objects.exclude(quantity_delta=0).exclude(planning_tracking_no='').filter(planning_tracking_no__isnull=False).only('balance_id','planning_tracking_no'),to_attr='_finance_tracking_entries'))
    from ...companies.scope import scope_queryset
    query=scope_queryset(query,filters.get("companyId"))
    from ...master_data.categories.tree import filter_categories
    query=filter_categories(query, filters, material_path='material')
    if filters.get('usableOnly'):
        from ...master_data.catalog_sync.readiness import usable_condition
        query=query.filter(usable_condition('material__'))
    from ..status import with_display_status
    query=with_display_status(query)
    if filters.get('barcode'):
        from ...application.barcode_reads import barcode_query
        query=barcode_query(query,filters['barcode'])
    if filters.get('ids'):
        try:ids=[int(value) for value in str(filters['ids']).split(',')]
        except ValueError:raise DomainError('库存 ID 列表无效',code='INVALID_FILTER') from None
        if len(ids)>200 or any(value<1 or value>=2**63 for value in ids):raise DomainError('库存 ID 列表无效',code='INVALID_FILTER')
        query=query.filter(pk__in=ids)
    for key,field in (("warehouseId","warehouse_id"),("materialId","material_id"),("lotId","lot_id"),("locationId","location_id")):
        value=filters.get(key)
        if value not in (None,"","all"):
            try:
                ident=int(value)
                if ident<1 or ident>=2**63: raise ValueError()
            except (ValueError,TypeError):
                raise DomainError("库存查询 ID 格式错误",code="INVALID_FILTER") from None
            query=query.filter(**{field:ident})
    keyword=str(filters.get("keyword",filters.get("q",""))).strip()
    if keyword:
        query=query.filter(Q(material__code__icontains=keyword)|Q(material__name__icontains=keyword)|Q(material__specification__icontains=keyword)|Q(lot__batch_no__icontains=keyword)|Q(lot__barcode__icontains=keyword)|Q(location__code__icontains=keyword))
    if filters.get('category') not in (None, '', 'all'):
        query=query.filter(Q(material__category_node__name=filters['category']) | Q(material__category_node__isnull=True, material__category=filters['category']))
    for key,field in (("status","display_status"),("batch","lot__batch_no")):
        value=filters.get(key)
        if value not in (None,"","all"):
            query=query.filter(**{field:'正常' if key == 'status' and value == '低于安全线' else value})
    for key,lookup in (("minAvailable","gte"),("maxAvailable","lte")):
        value=filters.get(key)
        if value not in (None,""):
            query=query.annotate(available_quantity=available_expression()).filter(**{"available_quantity__"+lookup:parse_quantity(value)})
    product=filters.get("productId")
    if product not in (None,"","all"):
        try: frontier={int(product)}
        except (ValueError,TypeError): raise DomainError("产品 ID 无效",code="INVALID_FILTER") from None
        seen=set()
        while frontier:
            seen.update(frontier)
            frontier=set(MaterialTreeRelation.objects.filter(parent_material_id__in=frontier).values_list("component_material_id",flat=True))-seen
        query=query.filter(material_id__in=seen)
    days=filters.get("lastMovementDays")
    if days not in (None,"","all"):
        from datetime import timedelta
        try:
            days=int(days)
            if days<0:raise ValueError()
        except (ValueError,TypeError): raise DomainError("最近变动天数无效",code="INVALID_FILTER") from None
        query=query.filter(last_movement_at__gte=timezone.now()-timedelta(days=days))
    from .filters import filter_columns
    return filter_columns(query,filters) if filters.get('filters') else query


def balance_row(row, categories=None):
    data=record_values(row)
    from ...master_data.catalog_sync.readiness import blocked_reason
    reason=blocked_reason(row.material)
    data.update({'businessUsable':not bool(reason),'blockedReason':reason})
    value=inventory_value(row.on_hand_quantity,row.lot.unit_cost)
    data.update({"materialCode":row.material.code,"materialName":row.material.name,"specification":row.material.specification,"category":row.material.category_node.name if row.material.category_node_id else row.material.category,"unit":row.material.unit,
                 "warehouseName":row.warehouse.name,"locationCode":row.location.code,"batchNo":row.lot.batch_no,
                 "materialStatus":row.material.status,"locationStatus":row.location.status,
                 "availableQuantity":format(available_quantity(row),".6f"),"unitCost":format(row.lot.unit_cost,".6f"),"inventoryValue":format(value,".6f"),
                 "receivedDate":row.lot.received_date.isoformat(),"companyId":str(row.warehouse.company_id),
                 "companyName":row.warehouse.company.name,"companyCode":row.warehouse.company.code,
                 "safetyQuantity":"0.000000",
                 "status":getattr(row,'display_status',row.status),
                 "materialBarcode":f"MAT-{row.material.code}","batchBarcode":row.lot.barcode or f"LOT-{row.lot.company.code}-{row.material.code}-{row.lot.batch_no}"})
    from ...master_data.categories.tree import catalog, metadata
    data.update(metadata(row.material.category_node, categories if categories is not None else catalog() if row.material.category_node_id else {}))
    return data


def query_balances(filters):
    query=balance_queryset(filters)
    from ...application.list_filters import order_list
    return {"items":order_list(query,filters.get('sort')), "summary":balance_summary(query), 'facets':balance_facets(filters)}


def value_expression():
    return Round(ExpressionWrapper(F('on_hand_quantity') * F('lot__unit_cost'), output_field=DecimalField(max_digits=50, decimal_places=12)), 6)


def balance_summary(query):
    rows=query.order_by().values('material__unit','warehouse__company_id').annotate(onHandQuantity=Sum('on_hand_quantity'),
        lockedQuantity=Sum('locked_quantity'), businessReservedQuantity=Sum('business_reserved_quantity'), availableQuantity=Sum(available_expression()))
    identity=Concat(Cast('warehouse__company_id',CharField()),Value(':'),Cast('material_id',CharField()))
    facts=query.aggregate(value=Sum(value_expression()), sku=Count('material_id',distinct=True), count=Count('pk'))
    units=defaultdict(lambda:defaultdict(Decimal))
    companies=set()
    for row in rows:
        companies.add(str(row['warehouse__company_id']))
        for key in ('onHandQuantity','lockedQuantity','businessReservedQuantity','availableQuantity'):units[row['material__unit']][key]+=row[key] or Decimal(0)
    return {'byUnit':[{'unit':unit,**{key:format(value,'.6f') for key,value in totals.items()}} for unit,totals in sorted(units.items())],
        'valueTotal':format(facts['value'] or 0,'.6f'), 'skuCount':facts['sku'], 'count':facts['count'], 'alerts':0,
        'companyIds':sorted(companies)}


def balance_facets(filters):
    from ...master_data.categories.tree import category_name
    scope=balance_queryset({key:value for key,value in filters.items() if key in {'companyId','warehouseId'}})
    warehouses=balance_queryset({key:value for key,value in filters.items() if key=='companyId'})
    grouped={}
    for row in warehouses.order_by().values('warehouse_id','warehouse__name','material__unit').annotate(
            count=Count('pk'),value=Sum(value_expression()),available=Sum(available_expression())):
        item=grouped.setdefault(row['warehouse_id'],{'id':str(row['warehouse_id']),'name':row['warehouse__name'],'count':0,'value':Decimal(0),'availableByUnit':[]})
        item['count']+=row['count']; item['value']+=row['value'] or Decimal(0)
        item['availableByUnit'].append({'unit':row['material__unit'],'quantity':format(row['available'],'.6f')})
    values=[{**grouped[key],'value':format(grouped[key]['value'],'.6f')} for key in sorted(grouped)]
    return {'categories':[{'id':row['category_display_name'],'label':row['category_display_name'],'count':row['count']}
            for row in scope.order_by().annotate(category_display_name=category_name('material')).values('category_display_name').annotate(count=Count('pk')).order_by('category_display_name')],
        'warehouses':values}
