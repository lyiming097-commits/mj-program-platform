from rest_framework.views import APIView

from ...access.queries import context
from ...shared.views import validated, item_response
from ..commands import execute
from ..production_sheets.queries import sheet_for
from . import serializers, services


class Context(APIView):
    def get(self, request, pk):
        ctx = context(request)
        query = serializers.Scope(data=request.query_params)
        query.is_valid(raise_exception=True)
        return item_response(services.context(ctx, sheet_for(ctx, pk), query.validated_data['productionLineIds']))


class Issue(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(serializers.Issue, request)
        sheet = sheet_for(ctx, pk)
        services.require_access(ctx, sheet)
        orders = list(services.selected_orders(sheet, data['productionLineIds']))
        services.refresh_materials(sheet, data['operationId'], orders)
        return item_response(execute(ctx, sheet.ledger_id, f'production-sheet-issue:{pk}', data,
                                    lambda: services.issue(ctx, sheet, data)))
