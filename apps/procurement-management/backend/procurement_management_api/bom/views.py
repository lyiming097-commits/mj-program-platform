from rest_framework.views import APIView
from ..shared.read_scopes import related_filters
from ..shared.views import ScopedReadView, validated, item_response
from ..access.queries import context
from .queries import visible_runs, run_detail
from .read_model import prepare_run_page
from .serializers import CalculateInput, ConfirmInput
from .services import calculate, confirm


class RunView(ScopedReadView):
    query = staticmethod(visible_runs)
    prepare_page = staticmethod(prepare_run_page)

    def get(self, request, pk=None):
        def query(ctx):
            return visible_runs(ctx).filter(**related_filters(request.query_params,{'taskId': 'task_product__task_id', 'taskProductId': 'task_product_id'}))
        self.query = query
        return super().get(request, pk)

    def serialize(self, run, ctx):
        # Startup needs saved planning facts, not the duplicated archive payload.
        workbench = self.request.query_params.get("projection") == "workbench"
        return run_detail(run, ctx, workbench=workbench,
                          split_only=workbench and self.kwargs.get("pk") is not None)

    def post(self, request):
        ctx = context(request)
        data = validated(CalculateInput, request)
        if data['liveInventory']:
            from ..tasks.parts_planning import preview
            return item_response(preview(ctx, data), status=201)
        return item_response(
            run_detail(calculate(ctx, data), ctx, workbench=data["projection"] == "workbench"),
            status=201,
        )


class PreviewView(APIView):
    def post(self, request):
        return item_response(
            calculate(
                context(request), validated(CalculateInput, request), preview=True
            )
        )


class ConfirmView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        return item_response(
            run_detail(confirm(ctx, pk, validated(ConfirmInput, request)), ctx)
        )
