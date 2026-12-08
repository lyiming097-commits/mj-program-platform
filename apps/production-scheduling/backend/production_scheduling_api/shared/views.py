from rest_framework.response import Response
from rest_framework.views import APIView
from .pagination import DomainPagination
from .serializers import record
from ..access.queries import context
from .errors import require


def validated(cls, request):
    serializer = cls(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def item_response(item, *, status=200):
    return Response({"ok": True, "item": item}, status=status)


def page_response(request, query, serialize=record, *, prepare=None):
    pager = DomainPagination()
    rows = pager.paginate_queryset(query, request)
    if prepare is not None:
        prepare(rows)
    return pager.get_paginated_response([serialize(x) for x in rows])
