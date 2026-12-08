from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ..platform_api.viewsets import WarehouseModelViewSet
from ..platform_api.permissions import ReadOrAppAdminPermission
from ..platform_api.serializers import DeleteSerializer, StringIdField
from ..platform_api.actor import actor_from_request
from .services import configuration_snapshot, save_configuration, configuration_command
from .snapshot_serializers import ConfigurationQuerySerializer


class ReorderInputSerializer(DeleteSerializer):
    ids = serializers.ListField(child=StringIdField(), required=False)


class ConfigurationViewSet(WarehouseModelViewSet):
    permission_classes = [IsAuthenticated, ReadOrAppAdminPermission]
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def snapshot_response(self, result, status=200):
        return Response(self.response_serializer_class(result).data, status=status)

    def list(self, request, *args, **kwargs):
        query = ConfigurationQuerySerializer(data=dict(request.query_params.items()))
        query.is_valid(raise_exception=True)
        return self.snapshot_response(configuration_snapshot(self.resource, query.validated_data.get('companyId')))

    def retrieve(self, request, *args, **kwargs):
        return self.list(request)

    def create(self, request, *args, **kwargs):
        return self.snapshot_response(save_configuration(self.resource, self.validate_input(), actor=actor_from_request(request)), status=201)

    def partial_update(self, request, *args, **kwargs):
        return self.snapshot_response(save_configuration(self.resource, self.validate_input(), actor=actor_from_request(request), pk=kwargs['pk']))

    def destroy(self, request, *args, **kwargs):
        return self.snapshot_response(save_configuration(self.resource, self.validate_input(DeleteSerializer), actor=actor_from_request(request), pk=kwargs['pk'], delete=True))


class FieldConfigurationViewSet(ConfigurationViewSet):
    @action(detail=False, methods=['post'])
    def reorder(self, request):
        return self.snapshot_response(configuration_command(self.resource, 'reorder', self.validate_input(ReorderInputSerializer), actor=actor_from_request(request)))

    @action(detail=False, methods=['post'])
    def reset(self, request):
        return self.snapshot_response(configuration_command(self.resource, 'reset', self.validate_input(DeleteSerializer), actor=actor_from_request(request)))
