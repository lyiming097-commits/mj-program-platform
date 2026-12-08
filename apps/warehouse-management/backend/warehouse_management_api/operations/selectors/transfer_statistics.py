"""Read transfer quantities, daily counts and pending identities in one grouped query."""
from collections import defaultdict
from decimal import Decimal
from datetime import timedelta
from django.db.models import Q, Sum
from ..models import TransferOrder


def facts(filters, today):
    company, warehouse = filters.get('companyId'), filters.get('warehouseId')
    query = TransferOrder.objects.filter(Q(received=False) | Q(planned_date__range=(today-timedelta(days=6),today)))
    if company not in (None, '', 'all'):
        query = query.filter(Q(company_id=company)|Q(to_warehouse__company_id=company))
    if warehouse not in (None, '', 'all'):
        query = query.filter(Q(from_warehouse_id=warehouse)|Q(to_warehouse_id=warehouse))
    rows = list(query.order_by().values('pk','company_id','to_warehouse__company_id',
        'from_warehouse_id','to_warehouse_id','planned_date','dispatched','received','lines__unit','lines__to_unit').annotate(quantity=Sum('lines__quantity')))
    result={}
    for incoming in (False, True):
        prefix='incoming' if incoming else 'outgoing'
        days, totals, pending = defaultdict(set), defaultdict(Decimal), set()
        for row in rows:
            side=row['to_warehouse__company_id'] if incoming else row['company_id']
            position=row['to_warehouse_id'] if incoming else row['from_warehouse_id']
            if company not in (None,'','all') and str(side)!=str(company):continue
            if warehouse not in (None,'','all') and str(position)!=str(warehouse):continue
            is_pending=(row['dispatched'] and not row['received']) if incoming else not row['dispatched']
            if is_pending:pending.add(row['pk'])
            if incoming and row['company_id']==row['to_warehouse__company_id']:continue
            if not row['received' if incoming else 'dispatched']:continue
            days[row['planned_date']].add(row['pk'])
            if row['planned_date']==today and row['quantity'] is not None:
                totals[row['lines__to_unit' if incoming else 'lines__unit'] or '']+=row['quantity']
        result[prefix+'Days']={day:len(ids) for day,ids in days.items()}
        result[prefix+'Quantities']=[{'unit':unit,'quantity':format(value,'.6f')} for unit,value in sorted(totals.items())]
        result[prefix+'Pending']=sorted(pending,reverse=True)
    return result


def merge_quantities(*groups):
    totals=defaultdict(Decimal)
    for group in groups:
        for row in group:totals[row['unit']]+=Decimal(row['quantity'])
    return [{'unit':unit,'quantity':format(value,'.6f')} for unit,value in sorted(totals.items())]


def pending_summary(query, transfer_ids, resource):
    query=query.exclude(status='已完成').order_by('-pk')
    if not transfer_ids:return query[:5]
    rows=[{'resource':resource,'id':pk} for pk in query.values_list('pk',flat=True)[:5]]
    rows.extend({'resource':'transfers','id':pk} for pk in transfer_ids[:5])
    return sorted(rows,key=lambda row:(row['id'],row['resource']),reverse=True)[:5]
