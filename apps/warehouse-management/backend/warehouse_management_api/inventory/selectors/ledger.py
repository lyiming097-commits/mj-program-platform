from datetime import datetime, time, timedelta
from decimal import Decimal

from django.utils import timezone
from django.db.models import Q, Sum

from warehouse_management_api.inventory.models import InventoryLedgerEntry
from ...application.contracts import parse_date
from ...application.errors import DomainError


def query_ledger(filters):
    allowed={"companyId","materialId","warehouseId","locationId","lotId","dateStart","dateEnd","fiscalYear","fiscalPeriod","page","pageSize"}
    allowed.update({'categoryId', 'includeDescendants', 'uncategorized'})
    if set(filters)-allowed:
        raise DomainError("台账查询条件无效",code="INVALID_FILTER")
    all_rows=InventoryLedgerEntry.objects.select_related("material", "warehouse__company").all()
    from ...companies.scope import scope_queryset
    all_rows=scope_queryset(all_rows,filters.get("companyId"))
    from ...master_data.categories.tree import filter_categories
    all_rows=filter_categories(all_rows, filters, material_path='material')
    for key,field in (("materialId","material_id"),("warehouseId","warehouse_id"),("locationId","location_id"),("lotId","lot_id")):
        if filters.get(key) not in (None,"","all"):
            try: ident=int(filters[key])
            except (ValueError,TypeError): raise DomainError("台账 ID 无效",code="INVALID_FILTER") from None
            all_rows=all_rows.filter(**{field:ident})
    start=timezone.make_aware(datetime.combine(parse_date(filters["dateStart"]),time.min)) if filters.get("dateStart") else None
    end=timezone.make_aware(datetime.combine(parse_date(filters["dateEnd"])+timedelta(days=1),time.min)) if filters.get("dateEnd") else None
    if start and end and start>=end:
        raise DomainError("截止日期不得早于开始日期",code="INVALID_DATE")
    query=all_rows
    if start:query=query.filter(occurred_at__gte=start)
    if end:query=query.filter(occurred_at__lt=end)
    if bool(filters.get("fiscalYear")) != bool(filters.get("fiscalPeriod")):
        raise DomainError("会计期间必须成对提供",code="INVALID_PERIOD")
    if filters.get("fiscalYear"):
        try: year,period=int(filters["fiscalYear"]),int(filters["fiscalPeriod"])
        except (ValueError,TypeError): raise DomainError("期间格式无效",code="INVALID_PERIOD") from None
        if year<1 or period<1:raise DomainError("期间必须为正整数",code="INVALID_PERIOD")
        query=query.filter(fiscal_year=year,fiscal_period=period)
    result={"items": query.order_by("pk")}
    history=all_rows.filter(occurred_at__lt=end) if end else all_rows
    period=Q(occurred_at__gte=start) if start else Q()
    facts=history.order_by().values('material_id','material__unit').annotate(
        opening=Sum('quantity_delta',filter=Q(occurred_at__lt=start)) if start else Sum('quantity_delta',filter=Q(pk__isnull=True)),
        inbound=Sum('quantity_delta',filter=period & Q(quantity_delta__gt=0)),
        outbound=Sum('quantity_delta',filter=period & Q(quantity_delta__lt=0)),
        closing=Sum('quantity_delta'))
    result['summary']={'byMaterial':[{'materialId':str(row['material_id']),'unit':row['material__unit'],
        'openingQuantity':format(row['opening'] or Decimal(0),'.6f'),
        'inboundQuantity':format(row['inbound'] or Decimal(0),'.6f'),
        'outboundQuantity':format(-(row['outbound'] or Decimal(0)),'.6f'),
        'closingQuantity':format(row['closing'] or Decimal(0),'.6f')} for row in facts]}
    return result
