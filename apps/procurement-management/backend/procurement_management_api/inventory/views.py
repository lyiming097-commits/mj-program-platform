from rest_framework.views import APIView
from ..shared.views import ScopedReadView, validated, item_response
from ..shared.serializers import record
from ..access.queries import context
from ..demands.queries import demand_detail
from .models import (
    InventoryPolicy,
    InventorySnapshot,
    InventoryReservation,
    InventoryTransferRequest,
)
from .queries import policy_projection
from .serializers import PolicyInput, PolicyUpdate, StockInput
from .services import save_policy, confirm_stock


def stock_query(ctx, model):
    ctx.require_business()
    return model.objects.all()


class PolicyView(ScopedReadView):
    query = staticmethod(lambda ctx: stock_query(ctx, InventoryPolicy))
    serialize = staticmethod(lambda obj, ctx: policy_projection(obj))

    def post(self, request, pk=None):
        if pk is not None:
            return self.http_method_not_allowed(request)
        return item_response(
            policy_projection(
                save_policy(context(request), validated(PolicyInput, request))
            ),
            status=201,
        )

    def put(self, request, pk=None):
        if pk is None:
            return self.http_method_not_allowed(request)
        return item_response(
            policy_projection(
                save_policy(context(request), validated(PolicyUpdate, request), pk)
            )
        )


class StockView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        return item_response(
            demand_detail(confirm_stock(ctx, pk, validated(StockInput, request)), ctx)
        )


class SnapshotView(ScopedReadView):
    query = staticmethod(
        lambda ctx: stock_query(ctx, InventorySnapshot).filter(is_current=True)
    )
    serialize = staticmethod(lambda obj, ctx: record(obj))


class ReservationView(ScopedReadView):
    query = staticmethod(lambda ctx: stock_query(ctx, InventoryReservation))
    serialize = staticmethod(lambda obj, ctx: record(obj))


class TransferView(ScopedReadView):
    query = staticmethod(lambda ctx: stock_query(ctx, InventoryTransferRequest))
    serialize = staticmethod(lambda obj, ctx: record(obj))
