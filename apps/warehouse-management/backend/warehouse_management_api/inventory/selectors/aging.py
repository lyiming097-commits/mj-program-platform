import re
from datetime import timedelta
from decimal import Decimal
from django.db.models import BooleanField,Case,Count,IntegerField,OuterRef,Q,Subquery,Sum,Value,When
from django.db.models.functions import Coalesce,Round
from django.utils import timezone

from warehouse_management_api.configuration.models import WarehouseParameter
from ...application.errors import DomainError
from .balances import balance_queryset,balance_row,value_expression
from ...application.paged_reads import ProjectedRows


def thresholds(company_id=None):
    result={"fastDays":45,"fastMoves":10,"agedDays":120,"agedMoves":2,"highValue":Decimal("50000")}
    values={row.name:row.value for row in WarehouseParameter.objects.filter(company_id=company_id,module_key="agingRules",status="启用")} if company_id not in (None,"","all") else {}
    fast=re.search(r"不超过\s*(\d+)\s*天.*?不少于\s*(\d+)\s*次",values.get("短库龄高频",""))
    aged=re.search(r"不少于\s*(\d+)\s*天.*?不超过\s*(\d+)\s*次",values.get("长库龄低频",""))
    high=re.search(r"不少于\s*([\d,]+)\s*元",values.get("高金额异常",""))
    if fast:result.update(fastDays=int(fast[1]),fastMoves=int(fast[2]))
    if aged:result.update(agedDays=int(aged[1]),agedMoves=int(aged[2]))
    if high:result["highValue"]=Decimal(high[1].replace(",",""))
    return result


def aging_queryset(filters):
    query=balance_queryset({key:value for key,value in filters.items() if key!="mode"})
    from ..models import InventoryLedgerEntry
    # Keep one row per balance. Joining the journal forces GROUP BY on the
    # correlated company-threshold annotations and repeats that work per move.
    moves=InventoryLedgerEntry.objects.filter(balance_id=OuterRef('pk'),
        occurred_at__gte=timezone.now()-timedelta(days=30),
        movement_type__in=['inbound','outbound','transfer_in','transfer_out']).order_by().values('balance_id').annotate(total=Count('pk')).values('total')
    query=query.annotate(actual_moves=Coalesce(Subquery(moves,output_field=IntegerField()),Value(0)))
    rule=thresholds(filters.get("companyId"))
    today=timezone.localdate()
    query=query.annotate(stock_value=Round(value_expression(),2))
    query=query.annotate(fast_flag=Case(When(lot__received_date__gte=today-timedelta(days=rule['fastDays']),
        actual_moves__gte=rule['fastMoves'],then=Value(True)),default=Value(False),output_field=BooleanField()),
        aged_flag=Case(When(lot__received_date__lte=today-timedelta(days=rule['agedDays']),
        actual_moves__lte=rule['agedMoves'],then=Value(True)),default=Value(False),output_field=BooleanField()))
    query=query.annotate(risk_flag=Case(When(Q(aged_flag=True)|~Q(status__in=['正常','低于安全线'])|
        Q(stock_value__gte=rule['highValue']),then=Value(True)),default=Value(False),output_field=BooleanField()))
    return query,rule,today


def aging_summary(query):
    facts=query.aggregate(total=Sum('stock_value'),aged=Sum('stock_value',filter=Q(aged_flag=True)),
        fast=Sum('stock_value',filter=Q(fast_flag=True)),risk=Count('pk',filter=Q(risk_flag=True)))
    return {'totalValue':format(facts['total'] or 0,'.6f'),'agedValue':format(facts['aged'] or 0,'.6f'),
            'fastValue':format(facts['fast'] or 0,'.6f'),'riskCount':facts['risk']}


def query_aging(filters):
    mode=filters.get('mode','all')
    if mode not in ('all','risk','fast','aged'):raise DomainError('库龄模式无效',code='INVALID_FILTER')
    query,rule,today=aging_queryset(filters)
    summary=aging_summary(query)
    if mode!='all':query=query.filter(**{{'risk':'risk_flag','fast':'fast_flag','aged':'aged_flag'}[mode]:True})
    if mode=='fast':query=query.order_by('-actual_moves','-lot__received_date','pk')
    elif mode=='aged':query=query.order_by('lot__received_date','actual_moves','pk')
    else:query=query.order_by('-risk_flag','-stock_value','pk')
    from ...master_data.categories.tree import catalog
    categories = None
    def project(row):
        nonlocal categories
        if categories is None and row.material.category_node_id:
            categories = catalog()
        data=balance_row(row, categories)
        data.update(ageDays=max((today-row.lot.received_date).days,0),movement30d=row.actual_moves,
            highFrequency=row.fast_flag,longIdle=row.aged_flag,abnormal=row.risk_flag)
        return data
    return {'businessDate':today.isoformat(),'items':ProjectedRows(query,project),
            'summary':summary,'thresholds':{key:str(value) for key,value in rule.items()}}
