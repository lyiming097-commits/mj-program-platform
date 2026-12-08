from rest_framework.response import Response
from ..platform_api.viewsets import WarehouseModelViewSet
from ..platform_api.actor import actor_from_request
from ..platform_api.serializers import CommandSerializer, DeleteSerializer
from ..application.errors import DomainError
from ..companies.scope import validate_payload_company
from ..application.document_deletion import delete_draft


class OperationViewSet(WarehouseModelViewSet):
    invalid_method_errors = {
        ('POST', True): '作业操作不支持',
        ('PATCH', False): '单据状态与记账标志不可直接编辑',
        ('DELETE', False): '需要有效草稿单据',
    }
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def create(self, request, *args, **kwargs):
        row = self.create_command(self.validate_input(), actor=actor_from_request(request))
        return Response({'ok': True, 'item': self.get_serializer(row).data}, status=201)

    def partial_update(self, request, *args, **kwargs):
        raise DomainError('单据状态与记账标志不可直接编辑', code='INVALID_OPERATION')

    def destroy(self, request, *args, **kwargs):
        delete_draft(self.queryset.model, kwargs['pk'], self.validate_input(DeleteSerializer), self.draft_states)
        return Response({'ok': True})

    def command_data(self, schema=CommandSerializer):
        data = self.validate_input(schema)
        validate_payload_company(data, self.get_object())
        return data

    def command_response(self, row, serializer_class=None):
        serializer = serializer_class or self.serializer_class
        return Response({'ok': True, 'items': serializer(row, many=True).data} if isinstance(row, list)
                        else {'ok': True, 'item': serializer(row).data})
