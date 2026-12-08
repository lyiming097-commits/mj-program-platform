from datetime import timedelta
from django.db.models import Sum,Count
from django.utils import timezone
from warehouse_management_api.operations.models import InboundOrder, InboundOrderLine, OutboundOrder, OutboundOrderLine
from ...inventory.selectors.balances import balance_queryset, balance_summary, balance_row
from ...inventory.selectors.aging import aging_queryset
from . import transfer_statistics as transfers


def by_unit(query,quantity):
    rows=query.values("unit").annotate(total=Sum(quantity)).order_by("unit")
    return [{"unit":row["unit"],"quantity":format(row["total"],".6f")} for row in rows]


def query_support(filters):
    from ...companies.scope import scope_queryset
    if filters['section']=='occupancy':
        from ...master_data.models import Warehouse
        query=scope_queryset(Warehouse.objects.all(),filters.get('companyId')).select_related('company')
        relation=next(field.name for field in Warehouse._meta.related_objects if field.related_model._meta.model_name=='warehouselocation')
        return {'ok':True,'items':[{'id':str(row.pk),'name':row.name,'companyName':row.company.name,
            'capacity':str(row.capacity),'locations':row.location_count} for row in query.annotate(location_count=Count(relation)).order_by('pk')[:4]]}
    from ..models import TransferOrder, InventoryCount
    items=[]
    for kind,model,date,description in [('inbound',InboundOrder,'document_date','party_name'),
            ('outbound',OutboundOrder,'document_date','target_name'),('transfer',TransferOrder,'planned_date','transfer_type'),
            ('count',InventoryCount,'planned_date','scope_description')]:
        query=scope_queryset(model.objects.all(),filters.get('companyId')).order_by('-'+date,'-pk')[:6]
        items.extend({'kind':kind,'id':str(row['pk']),'number':row['document_no'],'summary':row[description],
            'date':str(row[date])} for row in query.values('pk','document_no',date,description))
    return {'ok':True,'items':sorted(items,key=lambda row:(row['date'],int(row['id'])),reverse=True)[:6]}


def query_overview(filters):
    today=timezone.localdate()
    balances=balance_queryset(filters)
    stock=balance_summary(balances)
    from ...companies.scope import scope_queryset
    receipts=scope_queryset(InboundOrder.objects.all(),filters.get("companyId"))
    shipments=scope_queryset(OutboundOrder.objects.filter(transfer_order__isnull=True),filters.get("companyId"))
    if filters.get("warehouseId"):
        receipts=receipts.filter(warehouse_id=filters["warehouseId"])
        shipments=shipments.filter(warehouse_id=filters["warehouseId"])
    incoming=InboundOrderLine.objects.filter(inbound_order__in=receipts, inbound_order__stock_posted=True,inbound_order__document_date=today)
    outgoing=OutboundOrderLine.objects.filter(outbound_order__in=shipments,outbound_order__stock_posted=True,outbound_order__document_date=today)
    aging,_,_=aging_queryset(filters)
    risk=aging.filter(risk_flag=True).count()
    period=(today-timedelta(days=6), today)
    incoming_days={row["document_date"]:row["total"] for row in receipts.filter(document_date__range=period)
                   .order_by().values("document_date").annotate(total=Count("pk"))}
    outgoing_days={row["document_date"]:row["total"] for row in shipments.filter(document_date__range=period)
                   .order_by().values("document_date").annotate(total=Count("pk"))}
    transfer_facts=transfers.facts(filters,today)
    transfer_incoming_days=transfer_facts['incomingDays']
    transfer_outgoing_days=transfer_facts['outgoingDays']
    trend=[]
    for offset in range(6,-1,-1):
        day=today-timedelta(days=offset)
        trend.append({"date":day.isoformat(),"label":day.strftime("%m.%d"),"inbound":incoming_days.get(day,0)+transfer_incoming_days.get(day,0),"outbound":outgoing_days.get(day,0)+transfer_outgoing_days.get(day,0)})
    return {"ok":True,"businessDate":today.isoformat(),"metrics":{"stockValue":stock["valueTotal"],"todayInboundByUnit":transfers.merge_quantities(by_unit(incoming,"actual_quantity"),transfer_facts['incomingQuantities']),"todayOutboundByUnit":transfers.merge_quantities(by_unit(outgoing,"quantity"),transfer_facts['outgoingQuantities']),"agingRisk":risk},"trend":trend,
            'alerts':[],
            "pendingInbound":transfers.pending_summary(receipts,transfer_facts['incomingPending'],'inbound'),
            "pendingOutbound":transfers.pending_summary(shipments,transfer_facts['outgoingPending'],'outbound')}
