"""Complete overview work queues; slicing belongs to the HTTP pagination layer."""
from ..models import InboundOrder, OutboundOrder, TransferOrder
from ...companies.scope import scope_queryset
from ...inventory.selectors.balances import balance_queryset
from ...application.errors import DomainError


def pending_queryset(filters):
    scope = {key: filters[key] for key in ('companyId', 'warehouseId') if key in filters}
    warehouse_id = scope.get('warehouseId')
    if warehouse_id in (None, '', 'all'):
        scope.pop('warehouseId', None)
    else:
        try:
            scope['warehouseId'] = int(warehouse_id)
            if not 0 < scope['warehouseId'] < 2**63:
                raise ValueError()
        except (ValueError, TypeError, OverflowError):
            raise DomainError('仓库 ID 格式错误', code='INVALID_FILTER') from None
    if filters['kind'] == 'alerts':
        return balance_queryset(scope).none()
    model = InboundOrder if filters['kind'] == 'inbound' else OutboundOrder
    query = scope_queryset(model.objects.all(), scope.get('companyId'))
    if scope.get('warehouseId'):
        query = query.filter(warehouse_id=scope['warehouseId'])
    query = query.exclude(status='已完成').order_by('-pk')
    inbound = filters['kind'] == 'inbound'
    transfers = TransferOrder.objects.filter(dispatched=True, received=False) if inbound else TransferOrder.objects.filter(dispatched=False)
    company = scope.get('companyId')
    if company not in (None, '', 'all'):
        transfers = transfers.filter(**{'to_warehouse__company_id' if inbound else 'company_id': company})
    if scope.get('warehouseId'):
        transfers = transfers.filter(**{'to_warehouse_id' if inbound else 'from_warehouse_id': scope['warehouseId']})
    ids = list(transfers.values_list('pk', flat=True))
    if not ids:
        return query
    # Paginate identities first; full lines/events are hydrated for the page only.
    identities = [{'resource': filters['kind'], 'id': pk} for pk in query.values_list('pk', flat=True)]
    identities.extend({'resource': 'transfers', 'id': pk} for pk in ids)
    return sorted(identities, key=lambda row: (row['id'], row['resource']), reverse=True)
