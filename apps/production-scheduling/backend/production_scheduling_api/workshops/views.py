from rest_framework.views import APIView
from rest_framework.response import Response
from ..access.queries import context
from ..access.permissions import visible_tasks
from ..production.models import ProductionOrder
from ..production.queries import production_detail
from ..shared.services import find
from ..shared.views import validated, item_response, page_response
from ..shared.errors import require
from . import serializers as inputs, execution, warehouse, configuration
from .models import Workshop, WarehouseCollaboration
from .commands import execute
from .task_services import task_for, issue, reorder
from .queries import board, summary, detail, configuration as config_detail
from . import planning


class Board(APIView):
    def get(self, request):
        ctx = context(request)
        return page_response(request, board(ctx, request.query_params), summary)


class Configurations(APIView):
    def get(self, request):
        ctx = context(request)
        ctx.require_business()
        from .foundation import require_workshops
        require_workshops()
        query = Workshop.objects.all()
        return page_response(request, query, lambda obj: config_detail(obj, ctx))



class Sources(APIView):
    def get(self, request):
        ctx = context(request)
        query = ProductionOrder.objects.filter(task__in=visible_tasks(ctx), status="draft", external_revision__isnull=True)
        return page_response(request, query, lambda x: production_detail(x, ctx))


class Issue(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Issue, request)
        ctx.require_business()
        obj = find(ProductionOrder, pk)
        from ..access.permissions import require_task_writer
        require(visible_tasks(ctx).filter(pk=obj.task_id).exists(), '任务不存在或无权访问', status=404)
        require_task_writer(ctx, obj.task)
        from ..bom.material_requirements import production_inputs
        from ..bom.disposition_services import disposition_source
        from .material_refresh import refresh
        _, _, materials = production_inputs(obj)
        refresh(obj.task, data['operationId'], ['bom:'+disposition_source(line) for line in materials])
        return item_response(execute(ctx, obj.ledger_id, f"issue:{pk}", data, lambda: issue(ctx, obj, data)))


class Task(APIView):
    def get(self, request, pk):
        ctx = context(request)
        return item_response(detail(ctx, task_for(ctx, pk)))


class TaskCommand(APIView):
    actions = {"reports": (inputs.Report, execution.report), "handoffs": (inputs.Handoff, execution.handoff), "warehouse-requests": (inputs.Command, warehouse.request_receipt)}
    actions['plan'] = (inputs.Plan, planning.save_plan)
    from .feeding_services import confirm_existing
    actions['feeding-plan'] = (inputs.FeedingCommand, confirm_existing)
    from .route_execution import convert
    actions['convert-routing'] = (inputs.Issue, convert)

    def post(self, request, pk, action):
        ctx = context(request)
        ctx.require_business()
        cls, callback = self.actions[action]
        data = validated(cls, request)
        obj = task_for(ctx, pk)
        if action != 'plan' and obj.plan_details.get('preparationPending'):
            from .receipt_progress import require_workshop_execution
            require_workshop_execution(obj)
        if obj.plan_details.get('integrationBatchId') and action in ('reports','handoffs'):
            from ..production_bridge.execution import refresh
            refresh(obj,data['operationId'])
        if obj.plan_details.get('integrationBatchId') and action == 'warehouse-requests':
            from ..production_bridge.execution import warehouse_request
            return item_response(execute(ctx,obj.ledger_id,f'{action}:{pk}',data,
                lambda: warehouse_request(ctx,task_for(ctx,pk),data)))
        binding = None
        if action == 'warehouse-requests':
            from .models import WorkshopCommand
            if not WorkshopCommand.objects.filter(ledger_id=obj.ledger_id, operation_id=data['operationId']).exists():
                binding = warehouse.prepare_publication(ctx, obj)
            return item_response(execute(ctx, obj.ledger_id, f'{action}:{pk}', data,
                lambda: warehouse.request_receipt(ctx, task_for(ctx, pk), data, binding=binding)))
        return item_response(execute(ctx, obj.ledger_id, f"{action}:{pk}", data, lambda: callback(ctx, task_for(ctx, pk), data)))


class Configure(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Configuration, request)
        ctx.require_business()
        obj = find(Workshop, pk)
        return item_response(execute(ctx, obj.ledger_id, f"configure:{pk}", data, lambda: configuration.configure(ctx, find(Workshop, pk), data)))


class Reorder(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Reorder, request)
        ctx.require_business()
        obj = find(Workshop, pk)
        return item_response(execute(ctx, obj.ledger_id, f"reorder:{pk}", data, lambda: reorder(ctx, find(Workshop, pk), data)))


class Receipt(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(inputs.Receipt, request)
        ctx.require_business()
        obj = find(WarehouseCollaboration, pk)
        return item_response(execute(ctx, obj.ledger_id, f"receipt:{pk}", data, lambda: warehouse.attach_receipt(ctx, find(WarehouseCollaboration, pk), data)))
