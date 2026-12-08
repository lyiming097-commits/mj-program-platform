from rest_framework.response import Response
from rest_framework.views import APIView
from .pagination import DomainPagination
from .serializers import record
from ..access.queries import context
from .errors import require
from ..settings.resolver import settings_read_scope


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


class ScopedReadView(APIView):
    ledger_scoped = True
    query = None
    serialize = staticmethod(lambda obj, ctx: record(obj))
    prepare_page = None

    def get(self, request, pk=None):
        with settings_read_scope():
            ctx = context(request)
            query = self.query(ctx)
            if self.ledger_scoped and request.query_params.get("ledgerId") and any(
                f.name == "ledger" for f in query.model._meta.fields
            ):
                query = query.filter(ledger_id=request.query_params["ledgerId"])
            if pk is None:
                prepare = (lambda rows: self.prepare_page(rows, ctx)) if self.prepare_page else None
                return page_response(request, query, lambda x: self.serialize(x, ctx), prepare=prepare)
            obj = query.filter(pk=pk).first()
            require(obj is not None, "对象不存在或无权访问", code="NOT_FOUND", status=404)
            return item_response(self.serialize(obj, ctx))
