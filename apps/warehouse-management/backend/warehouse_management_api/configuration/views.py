from .models import InventoryQueryField, MovementListField, DashboardWidget, WarehouseParameter
from .serializers import InventoryQueryFieldSerializer, MovementListFieldSerializer, MovementListFieldInputSerializer, DashboardWidgetSerializer, DashboardWidgetInputSerializer, WarehouseParameterSerializer, WarehouseParameterInputSerializer
from .base_views import ConfigurationViewSet, FieldConfigurationViewSet
from .snapshot_serializers import QueryFieldResponseSerializer, MovementFieldResponseSerializer, WidgetResponseSerializer, ParameterResponseSerializer
from rest_framework.decorators import action
from .base_views import ReorderInputSerializer
from .services import configuration_command
from ..platform_api.actor import actor_from_request

class InventoryQueryFieldViewSet(ConfigurationViewSet):
    # Retain existing definitions for older read clients; the current ledger
    # uses fixed header filters and no longer exposes this configuration.
    http_method_names = ['get', 'head', 'options']
    resource = 'inventory-query-fields'
    queryset = InventoryQueryField.objects.all()
    serializer_class = InventoryQueryFieldSerializer
    response_serializer_class = QueryFieldResponseSerializer

class MovementListFieldViewSet(FieldConfigurationViewSet):
    resource = 'movement-list-fields'
    queryset = MovementListField.objects.all()
    serializer_class = MovementListFieldSerializer
    input_serializer_class = MovementListFieldInputSerializer
    response_serializer_class = MovementFieldResponseSerializer

class DashboardWidgetViewSet(ConfigurationViewSet):
    resource = 'dashboard-widgets'
    queryset = DashboardWidget.objects.all()
    serializer_class = DashboardWidgetSerializer
    input_serializer_class = DashboardWidgetInputSerializer
    response_serializer_class = WidgetResponseSerializer

    @action(detail=False,methods=['post'])
    def reorder(self,request):
        return self.snapshot_response(configuration_command(self.resource,'reorder',self.validate_input(ReorderInputSerializer),actor=actor_from_request(request)))

class WarehouseParameterViewSet(ConfigurationViewSet):
    resource = 'parameters'
    queryset = WarehouseParameter.objects.all()
    serializer_class = WarehouseParameterSerializer
    input_serializer_class = WarehouseParameterInputSerializer
    response_serializer_class = ParameterResponseSerializer
