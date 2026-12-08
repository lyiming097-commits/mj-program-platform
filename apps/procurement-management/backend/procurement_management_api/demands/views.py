from ..shared.views import ScopedReadView, validated, item_response
from ..access.queries import context
from ..access.permissions import visible_demands
from .queries import demand_detail
from .read_model import prepare_demand_page
from .serializers import DemandInput, DemandUpdate
from .services import save_demand


class DemandView(ScopedReadView):
    query = staticmethod(visible_demands)
    serialize = staticmethod(demand_detail)
    prepare_page = staticmethod(prepare_demand_page)

    def post(self, request, pk=None):
        if pk is not None:
            return self.http_method_not_allowed(request)
        ctx = context(request)
        return item_response(
            demand_detail(save_demand(ctx, validated(DemandInput, request)), ctx),
            status=201,
        )

    def put(self, request, pk=None):
        if pk is None:
            return self.http_method_not_allowed(request)
        ctx = context(request)
        return item_response(
            demand_detail(save_demand(ctx, validated(DemandUpdate, request), pk), ctx)
        )
