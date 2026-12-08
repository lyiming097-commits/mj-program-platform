from ..shared.read_scopes import related_filters
from ..shared.views import ScopedReadView
from .queries import visible_production, production_detail
from .read_model import prepare_production_page
from .read_scope import production_read_scope
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.errors import require
from ..shared.views import validated, item_response
from ..workshops.commands import execute
from .completion import detail as completion_detail


class ProductionView(ScopedReadView):
    query = staticmethod(visible_production)
    serialize = staticmethod(production_detail)
    prepare_page = staticmethod(prepare_production_page)

    def get(self, request, pk=None):
        def query(ctx):
            return visible_production(ctx).filter(**related_filters(request.query_params,{'taskId': 'task_id', 'taskProductId': 'disposition__bom_run_line__run__task_product_id'}))
        self.query = query
        with production_read_scope():
            return super().get(request, pk)


class ManualCompletionView(APIView):
    def get(self, request, pk):
        ctx = context(request)
        ctx.require_business()
        order = visible_production(ctx).filter(pk=pk).first()
        require(order is not None, '生产单不存在或无权访问', status=404)
        return item_response(completion_detail(order))
