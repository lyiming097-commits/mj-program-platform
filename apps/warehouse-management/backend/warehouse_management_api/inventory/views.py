from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet
from ..platform_api.viewsets import WarehouseReadOnlyViewSet
from ..platform_api.actor import actor_from_request
from ..platform_api.pagination import WarehousePagination
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from .models import InventoryBalance, InventoryLedgerEntry, InventoryAdjustment, InitialStockImport
from .serializers import InventoryBalanceDetailSerializer, InventoryLedgerEntrySerializer, InventoryAdjustmentSerializer, InitialStockImportSerializer, InitialStockImportListSerializer
from .commands import LockInput, AdjustmentInput, BalanceQuerySerializer, LedgerQuerySerializer, AgingQuerySerializer
from .response_serializers import InventoryAgingRowSerializer, AgingMetadataSerializer, BalanceMetadataSerializer
from .selectors.balances import query_balances
from .selectors.ledger import query_ledger
from .selectors.aging import query_aging
from ..operations.models import InventoryCount
from ..operations.serializers import InventoryCountSerializer
from ..application.stock_adjustment import adjust_stock, set_locked_quantity


class ProjectionListMixin:
    def projection_response(self, query, schema, serializer, metadata_serializer=None):
        filters = schema(data=dict(self.request.query_params.items()))
        filters.is_valid(raise_exception=True)
        result = query(filters.validated_data)
        page = self.paginate_queryset(result.pop('items'))
        data = serializer(page, many=True).data
        response = self.get_paginated_response(data)
        response.data.update(metadata_serializer(result).data if metadata_serializer else result)
        return response


class BalanceViewSet(ProjectionListMixin, WarehouseReadOnlyViewSet):
    queryset = InventoryBalance.objects.all()
    serializer_class = InventoryBalanceDetailSerializer

    def list(self, request, *args, **kwargs):
        if request.query_params.get('options'):
            from .selectors.options import balance_options
            page = self.paginate_queryset(balance_options(dict(request.query_params.items())))
            return self.get_paginated_response(list(page))
        return self.projection_response(query_balances, BalanceQuerySerializer, self.serializer_class, BalanceMetadataSerializer)

    def retrieve(self, request, *args, **kwargs):
        return Response({'ok': True, 'item': self.get_serializer(self.get_object()).data})

    def set_lock(self, quantity, data):
        row = self.get_object()
        validate_payload_company(data, row)
        changed = set_locked_quantity(row.pk, quantity, actor=actor_from_request(self.request), key=data.get('key'))
        return Response({'ok': True, 'item': self.get_serializer(changed).data})

    @action(detail=True, methods=['post'])
    def lock(self, request, pk=None):
        data = self.validate_input(LockInput)
        return self.set_lock(data.get('lockedQuantity'), data)

    @action(detail=True, methods=['post'])
    def unlock(self, request, pk=None):
        return self.set_lock('0', self.validate_input(LockInput))


class LedgerViewSet(ProjectionListMixin, WarehouseReadOnlyViewSet):
    queryset = InventoryLedgerEntry.objects.all()
    serializer_class = InventoryLedgerEntrySerializer

    def list(self, request, *args, **kwargs):
        return self.projection_response(query_ledger, LedgerQuerySerializer, self.serializer_class)

    def create(self, request):
        raise DomainError('库存事实只能通过指定记账用例变更', code='INVALID_OPERATION')


class AgingViewSet(ProjectionListMixin, GenericViewSet):
    pagination_class = WarehousePagination

    def list(self, request):
        return self.projection_response(query_aging, AgingQuerySerializer, InventoryAgingRowSerializer, AgingMetadataSerializer)


class AdjustmentViewSet(WarehouseReadOnlyViewSet):
    queryset = InventoryAdjustment.objects.all()
    serializer_class = InventoryAdjustmentSerializer

    def create(self, request):
        data = self.validate_input(AdjustmentInput)
        row = adjust_stock(data, actor=actor_from_request(request), key=data.get('key'))
        return Response({'ok': True, 'item': self.get_serializer(row).data}, status=201)


class InitialImportViewSet(WarehouseReadOnlyViewSet):
    queryset = InitialStockImport.objects.all()
    serializer_class = InitialStockImportSerializer

    def get_serializer_class(self):
        return InitialStockImportListSerializer if self.action == 'list' else self.serializer_class


class CountViewSet(WarehouseReadOnlyViewSet):
    queryset = InventoryCount.objects.all()
    serializer_class = InventoryCountSerializer
