"""HTTP projections for a page of globally selected document identities."""
from collections import defaultdict
from ..source_documents.serializers import PurchaseOrderSerializer, ProductionTaskSerializer, SalesRequestSerializer
from ..source_documents.outsourced_api import OutsourcedOrderSerializer
from ..source_documents.selectors.read_optimization import source_read_queryset
from .serializers import InboundOrderSerializer, OutboundOrderSerializer, TransferOrderSerializer

SERIALIZERS={'purchaseOrders':PurchaseOrderSerializer,'productionTasks':ProductionTaskSerializer,
    'salesRequests':SalesRequestSerializer,'outsourcedOrders':OutsourcedOrderSerializer,
    'inbound':InboundOrderSerializer,'outbound':OutboundOrderSerializer,'transfers':TransferOrderSerializer}


def hydrate_page(page, queries, *, request=None):
    grouped=defaultdict(list)
    for row in page:grouped[row['group']].append(row['id'])
    records={}
    for group,ids in grouped.items():
        query=queries[group].filter(pk__in=ids)
        if group.progress:query=source_read_queryset(query)
        for record in SERIALIZERS[group.resource](query,many=True,context={'request':request}).data:
            records[group.resource+':'+record['id']]=record
    from .selectors.movement_lists import TRANSFER_IN
    return [{**records[row['group'].resource+':'+str(row['id'])], 'resource':row['group'].resource,
        'sourceType':row['group'].source_type,'recordKey':row['recordKey'],'listStatus':row['status'],
        **({'movementDirection':'inbound'} if row['group'] is TRANSFER_IN else {})} for row in page]
