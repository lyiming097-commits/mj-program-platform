from django.db.models import QuerySet
from rest_framework.pagination import BasePagination
from rest_framework.response import Response
from .exceptions import DomainError


class WarehousePagination(BasePagination):
    def paginate_queryset(self, queryset, request, view=None):
        try:
            self.page = int(request.query_params.get('page', 1))
            self.size = int(request.query_params.get('pageSize', 50))
        except (TypeError, ValueError):
            raise DomainError('分页格式错误', code='INVALID_PAGINATION') from None
        if self.page < 1 or not 1 <= self.size <= 200:
            raise DomainError('分页范围错误', code='INVALID_PAGINATION')
        self.total = queryset.count() if isinstance(queryset, QuerySet) else len(queryset)
        if isinstance(queryset, QuerySet) and not queryset.ordered:
            queryset = queryset.order_by('pk')
        return queryset[(self.page - 1) * self.size:self.page * self.size]

    def get_paginated_response(self, data):
        return Response({'ok': True, 'items': data, 'pagination': {
            'page': self.page, 'pageSize': self.size, 'total': self.total}})
