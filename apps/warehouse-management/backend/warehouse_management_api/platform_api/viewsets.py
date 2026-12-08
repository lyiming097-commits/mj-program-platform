from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet
from ..application.common import get_object
from ..application.querying import search_queryset
from .pagination import WarehousePagination
from .serializers import ListQuerySerializer
from .exceptions import DomainError
from ..companies.scope import company_path, validate_payload_company


class ResourceAccessMixin:
    lookup_value_regex = r'\d+'

    def get_object(self):
        return get_object(self.queryset.model, self.kwargs['pk'])

    def validate_input(self, serializer_class=None):
        serializer = (serializer_class or self.input_serializer_class)(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        if self.queryset.model._meta.model_name != 'warehousecompany' and company_path(self.queryset.model):
            validate_payload_company(serializer.validated_data, required=True)
        return serializer.validated_data


class ResourceReadMixin(ResourceAccessMixin):
    pagination_class = WarehousePagination
    invalid_method_errors = {}

    def http_method_not_allowed(self, request, *args, **kwargs):
        message = self.invalid_method_errors.get((request.method, bool(kwargs.get('pk'))))
        if message:
            raise DomainError(message, code='INVALID_OPERATION')
        return super().http_method_not_allowed(request, *args, **kwargs)

    def get_queryset(self):
        schema = ListQuerySerializer(data=dict(self.request.query_params.items()))
        schema.is_valid(raise_exception=True)
        return search_queryset(self.queryset.all(), schema.validated_data)

    def retrieve(self, request, *args, **kwargs):
        return Response({'ok': True, 'item': self.get_serializer(self.get_object()).data})

    def list(self, request, *args, **kwargs):
        from ..application.list_filters import list_summary
        query = self.filter_queryset(self.get_queryset())
        summary = list_summary(query)
        if request.query_params.get('summaryOnly') in ('true','1'):
            return Response({'ok':True,'items':[],'pagination':{'page':1,'pageSize':50,'total':summary['count']},'summary':summary})
        page = self.paginate_queryset(query)
        response = self.get_paginated_response(self.get_serializer(page, many=True).data)
        response.data['summary'] = summary
        return response


class WarehouseReadOnlyViewSet(ResourceReadMixin, ReadOnlyModelViewSet):
    pass


class WarehouseModelViewSet(ResourceReadMixin, ModelViewSet):
    pass
