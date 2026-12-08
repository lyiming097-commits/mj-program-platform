from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from ..platform_api.permissions import ReadOrAppAdminPermission
from ..platform_api.viewsets import WarehouseModelViewSet
from ..platform_api.serializers import DeleteSerializer
from ..master_data.services import save_resource, delete_resource


class MasterDataViewSet(WarehouseModelViewSet):
    read_related = {
        'warehouse': ('company',),
        'warehouselocation': ('warehouse__company',),
        'materialcompanyprofile': ('company', 'default_warehouse', 'material'),
        'material': ('category_node','catalog_binding'),
        'materialtreerelation': ('component_material',),
        'barcoderule': ('company',),
        'barcodelabel': ('company',),
        'barcodelabelwarehousescope': ('barcode_label__company', 'warehouse'),
    }

    def get_queryset(self):
        queryset = super().get_queryset()
        related = self.read_related.get(queryset.model._meta.model_name, ())
        return queryset.select_related(*related) if related else queryset

    invalid_method_errors = {
        ('POST', True): '请使用 PATCH 更新记录',
        ('PATCH', False): '需要记录 ID',
        ('DELETE', False): '需要记录 ID',
    }
    permission_classes = [IsAuthenticated, ReadOrAppAdminPermission]

    def create(self, request, *args, **kwargs):
        row = save_resource(self.queryset.model, self.validate_input())
        return Response({'ok': True, 'item': self.get_serializer(row).data}, status=201)

    def partial_update(self, request, *args, **kwargs):
        row = save_resource(self.queryset.model, self.validate_input(), pk=kwargs['pk'])
        return Response({'ok': True, 'item': self.get_serializer(row).data})

    def destroy(self, request, *args, **kwargs):
        delete_resource(self.queryset.model, kwargs['pk'], payload=self.validate_input(DeleteSerializer))
        return Response({'ok': True})

    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
