from django.db import connection
from rest_framework.response import Response
from rest_framework.views import APIView
from .authentication import raw_request
from .permissions import PublicHealthPermission
from .org_client import AuthOrgClientError
from ..access.rules import get_request_app_permission, APP_PERMISSION_ADMIN
from ..operations.selectors.overview import query_overview
from .overview_serializers import OverviewQuerySerializer, OverviewResponseSerializer
from .serializers import HealthResponseSerializer, SessionResponseSerializer


class CandidateView(APIView):
    """Read-only, whitelisted suggestions for warehouse filters and forms."""

    def get(self, request):
        from ..companies.models import WarehouseCompany
        from ..master_data.models import Material, Warehouse, WarehouseLocation
        from ..inventory.models import InventoryBalance
        from ..operations.models import InventoryCount, PurchaseReturn, TransferOrder, InboundOrder, OutboundOrder, ProductionRequisition
        from ..source_documents.models import PurchaseOrder, ProductionTask, SalesRequest, OutsourcedOrder
        from ..application.list_candidates import list_candidates

        resources = {
            'master-data/companies': WarehouseCompany,
            'master-data/materials': Material,
            'master-data/warehouses': Warehouse,
            'master-data/locations': WarehouseLocation,
            'inventory/balances': InventoryBalance,
            'inventory/aging': InventoryBalance,
            'operations/counts': InventoryCount,
            'operations/transfers': TransferOrder,
            'operations/inbound': InboundOrder,
            'operations/outbound': OutboundOrder,
            'operations/requisitions': ProductionRequisition,
            'operations/purchase-returns': PurchaseReturn,
            'source-documents/purchase-orders': PurchaseOrder,
            'source-documents/production-tasks': ProductionTask,
            'source-documents/sales-requests': SalesRequest,
            'source-documents/outsourced-orders': OutsourcedOrder,
        }
        resource = request.query_params.get('resource', '')
        if resource in ('operations/movement-sources', 'operations/movement-records'):
            from ..operations.selectors.movement_candidates import movement_candidates
            params = dict(request.query_params.items())
            params['direction'] = request.query_params.get('direction', 'inbound')
            params['sourceType'] = request.query_params.get('sourceType', 'all')
            params['view'] = 'records' if resource.endswith('records') else 'sources'
            return Response(movement_candidates(params))
        model = resources.get(resource)
        if model is None:
            from .exceptions import DomainError
            raise DomainError('候选资源无效', code='INVALID_FILTER')
        if resource == 'inventory/balances' and request.query_params.get('options'):
            from ..inventory.selectors.options import balance_options
            from .pagination import WarehousePagination
            pagination = WarehousePagination()
            page = pagination.paginate_queryset(balance_options(dict(request.query_params.items())), request)
            return pagination.get_paginated_response(list(page))
        params = {key: value for key, value in request.query_params.items() if key != 'resource'}
        if resource in ('inventory/balances', 'inventory/aging'):
            from ..inventory.selectors.candidates import inventory_candidates
            return Response(inventory_candidates(params, aging=resource == 'inventory/aging'))
        return Response(list_candidates(model.objects.all(), params))


class HealthView(APIView):
    permission_classes = [PublicHealthPermission]
    authentication_classes = []

    def get(self, request):
        return Response(HealthResponseSerializer({'ok': True}).data)


class ReadyView(HealthView):
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
                cursor.fetchone()
        except Exception:
            return Response(HealthResponseSerializer({'ok': False, 'code': 'DATABASE_UNAVAILABLE', 'database': 'unavailable'}).data, status=503)
        return Response(HealthResponseSerializer({'ok': True, 'database': 'ok'}).data)


class SessionView(APIView):
    def get(self, request):
        identity = raw_request(request)
        try:
            permission = get_request_app_permission(identity)
        except AuthOrgClientError:
            permission = ''
        return Response(SessionResponseSerializer({'ok': True, 'userId': identity.auth_user_id, 'name': identity.auth_user_name,
                         'actorUserId': identity.auth_actor_user_id, 'actorName': identity.auth_actor_name,
                         'isProxying': identity.auth_is_proxy, 'canUseSystemAdmin': identity.auth_can_use_system_admin,
                         'appPermission': permission, 'canManageApp': permission == APP_PERMISSION_ADMIN}).data)


class OverviewView(APIView):
    def get(self, request):
        query = OverviewQuerySerializer(data=dict(request.query_params.items()))
        query.is_valid(raise_exception=True)
        if query.validated_data.get('section') == 'pending':
            from ..operations.selectors.pending import pending_queryset
            from .overview_serializers import pending_rows
            from .pagination import WarehousePagination
            pagination = WarehousePagination()
            rows = pagination.paginate_queryset(pending_queryset(query.validated_data), request)
            return pagination.get_paginated_response(pending_rows(query.validated_data['kind'], rows, {'request':request}))
        if query.validated_data.get('section'):
            from ..operations.selectors.overview import query_support
            return Response(query_support(query.validated_data))
        return Response(OverviewResponseSerializer(query_overview(query.validated_data), context={'request':request}).data)
