from rest_framework.viewsets import ViewSet
from rest_framework.response import Response
from ..platform_api.pagination import WarehousePagination
from .selectors.movement_lists import list_identities, list_summary
from .paged_representations import hydrate_page


class MovementSourcesViewSet(ViewSet):
    records = False

    def list(self, request):
        identities, queries = list_identities(request.query_params, self.records)
        pagination = WarehousePagination()
        page = pagination.paginate_queryset(identities, request)
        response = pagination.get_paginated_response(hydrate_page(page, queries, request=request))
        response.data['summary'] = list_summary(identities)
        return response


class MovementRecordsViewSet(MovementSourcesViewSet):
    records = True
