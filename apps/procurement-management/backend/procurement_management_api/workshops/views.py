from rest_framework.views import APIView
from ..access.queries import context
from ..shared.services import find
from ..shared.views import validated, item_response, page_response
from . import serializers as inputs, execution, warehouse
from .models import Workshop, WarehouseCollaboration
from .commands import execute
from .task_services import task_for
from .queries import board, summary, detail, configuration as config_detail
from .references import reference_rows


class Board(APIView):
    def get(self, request):
        ctx = context(request)
        references = reference_rows(ctx, request.query_params)
        if not references:
            return page_response(request, board(ctx, request.query_params), summary)
        rows = [summary(x) for x in board(ctx, request.query_params)] + references
        if request.query_params.get("view", "date") == "date":
            rows.sort(key=lambda x: (x.get("plannedStart") or "9999-12-31", x["requiredDate"] or "9999-12-31", x["sequence"], x["id"]))
        else:
            rows.sort(key=lambda x: (x["sequence"], x["orderNumber"], x["id"]))
        return page_response(request, rows, lambda x: x)


class Configurations(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        query = Workshop.objects.all()
        if request.query_params.get("ledgerId"):
            query = query.filter(ledger_id=request.query_params["ledgerId"])
        return page_response(request, query, lambda obj: config_detail(obj, ctx))

class Task(APIView):
    def get(self, request, pk):
        ctx = context(request)
        external = next((x for x in reference_rows(ctx, {}) if x["id"] == str(pk)), None)
        if external:
            return item_response(external)
        return item_response(detail(ctx, task_for(ctx, pk)))


class TaskCommand(APIView):
    actions = {"reports": (inputs.Report, execution.report), "handoffs": (inputs.Handoff, execution.handoff), "warehouse-requests": (inputs.Command, warehouse.request_receipt)}

    def post(self, request, pk, action):
        ctx = context(request)
        ctx.require_business()
        cls, callback = self.actions[action]
        data = validated(cls, request)
        obj = task_for(ctx, pk)
        binding = None
        if action == 'warehouse-requests':
            from .models import WorkshopCommand
            if not WorkshopCommand.objects.filter(ledger_id=obj.ledger_id, operation_id=data['operationId']).exists():
                binding = warehouse.prepare_publication(ctx, obj)
            return item_response(execute(ctx, obj.ledger_id, f'{action}:{pk}', data,
                lambda: warehouse.request_receipt(ctx, task_for(ctx, pk), data, binding=binding)))
        return item_response(execute(ctx, obj.ledger_id, f"{action}:{pk}", data, lambda: callback(ctx, task_for(ctx, pk), data)))


class Receipt(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Receipt, request)
        ctx.require_business()
        obj = find(WarehouseCollaboration, pk)
        return item_response(execute(ctx, obj.ledger_id, f"receipt:{pk}", data, lambda: warehouse.attach_receipt(ctx, find(WarehouseCollaboration, pk), data)))
