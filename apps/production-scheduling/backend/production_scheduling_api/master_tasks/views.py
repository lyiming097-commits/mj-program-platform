from rest_framework.views import APIView
from rest_framework import serializers as s
from ..access.queries import context
from ..shared.views import validated
from ..workshops.aps.inputs import SheetQuery, SheetDetailQuery
from ..workshops.aps.views import consistent_read, response, sheet_plan
from . import queries


class DetailQuery(SheetDetailQuery):
    page = s.IntegerField(min_value=1, default=1)
    pageSize = s.ChoiceField(choices=[20, 50, 100], default=20)


class MasterQuery(SheetQuery):
    risk = s.ChoiceField(choices=['', 'any', 'overdue', 'delivery', 'hours', 'material', 'shortage', 'execution', 'source'], default='')


class List(APIView):
    def post(self, request):
        ctx, data = context(request), validated(MasterQuery, request)
        ctx.require_business()
        with consistent_read(): return response(queries.page(ctx, data, sheet_plan(data.get('planId'))))


class Detail(APIView):
    def get(self, request, pk):
        ctx = context(request); ctx.require_business()
        serializer = DetailQuery(data=request.query_params); serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with consistent_read(): return response(queries.detail(ctx, pk, data, sheet_plan(data.get('planId'))), True)
