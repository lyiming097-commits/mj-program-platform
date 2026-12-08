from rest_framework import serializers
from rest_framework.views import APIView
from ..shared.views import ScopedReadView, validated, item_response
from ..access.queries import context
from ..access.permissions import visible_tasks
from ..shared.errors import require
from ..shared.pagination import DomainPagination
from ..settings.resolver import settings_read_scope
from .queries import task_detail
from .execution_detail import build_execution_detail, visible_task
from .serializers import (
    ArchiveInput,
    AssignmentsInput,
    ExecutionOperationInput,
    NodeRecordInput,
    ReceiveInput,
    ReviewInput,
    SourceChangeInput,
)
from . import services
from .flow_inputs import TechnicalInput, PreparationInput, FinishedInboundInput, ExpenseConfirmationInput, NoExternalInput, TaskExpenseInput
from .flow_inputs import PreparationUpdateInput
from .flow_services import execute
from .flow_inputs import DirectPurchaseInput
from .flow_inputs import AssemblyCompletionInboundInput


class TaskView(ScopedReadView):
    query = staticmethod(visible_tasks)
    serialize = staticmethod(task_detail)

    def get(self, request, pk=None):
        from .read_model import prepare_task_page, task_read_query
        with settings_read_scope():
            if pk is not None:
                return super().get(request, pk)
            ctx = context(request)
            query = self.query(ctx)
            if request.query_params.get("ledgerId"):
                query = query.filter(ledger_id=request.query_params["ledgerId"])
            pager = DomainPagination()
            rows = pager.paginate_queryset(task_read_query(query), request)
            prepare_task_page(rows)
            return pager.get_paginated_response([task_detail(row, ctx) for row in rows])


class TaskAction(APIView):
    actions = {
        "review": (ReviewInput, services.review_task),
        "receive": (ReceiveInput, services.receive_task),
        "source-change": (SourceChangeInput, services.request_source_change),
        "assignments": (AssignmentsInput, services.change_assignments),
    }

    def post(self, request, pk, operation):
        cls, service = self.actions[operation]
        ctx = context(request)
        if operation == "review":
            ctx.require_approve()
        data = validated(cls, request)
        task = service(ctx, pk, data)
        if operation == "receive" and data.get("reassignments") and not visible_tasks(ctx).filter(pk=pk).exists():
            return item_response(None)
        return item_response(task_detail(task, ctx))


class PreparationProjectionInput(serializers.Serializer):
    productId = serializers.UUIDField()
    splitKey = serializers.CharField(max_length=128, allow_blank=True, trim_whitespace=False)


class TaskExecutionDetail(APIView):
    def get(self, request, pk):
        from .execution_read_model import prepare_execution_read
        with settings_read_scope():
            ctx = context(request)
            task = visible_task(ctx, pk)
            require(task is not None, "对象不存在或无权访问", code="NOT_FOUND", status=404)
            requested_ledger = request.query_params.get("ledgerId")
            require(
                not requested_ledger or str(task.ledger_id) == str(requested_ledger),
                "对象不存在或无权访问",
                code="NOT_FOUND",
                status=404,
            )
            projection = request.query_params.get("projection", "full")
            require(projection in {"full", "preparation"}, "不支持的执行详情投影")
            if projection == "preparation":
                from .preparation_projection import preparation_projection
                query = PreparationProjectionInput(data=request.query_params)
                query.is_valid(raise_exception=True)
                return item_response(preparation_projection(task, ctx, query.validated_data))
            prepare_execution_read(task)
            return item_response(build_execution_detail(task, ctx))


class TaskExecutionOperation(APIView):
    def put(self, request, pk, operation_id):
        ctx = context(request)
        row = services.update_execution_operation(
            ctx, pk, operation_id, validated(ExecutionOperationInput, request)
        )
        return item_response({"id": str(row.pk), "version": str(row.row_version), "status": row.status})


class TaskNodeRecordView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        row = services.create_node_record(ctx, pk, validated(NodeRecordInput, request))
        return item_response({"id": str(row.pk), "nodeId": row.node_id, "version": str(row.row_version)}, status=201)


class TaskArchiveView(APIView):
    def post(self, request, pk):
        ctx = context(request)
        row = services.archive_task(ctx, pk, validated(ArchiveInput, request))
        return item_response({"id": str(row.pk), "status": row.status, "version": str(row.row_version)})


class TaskFlowCommand(APIView):
    inputs = {"preparation-update": PreparationUpdateInput, "technical": TechnicalInput, "preparation": PreparationInput, "expense-confirmation": ExpenseConfirmationInput, "no-external-purchase": NoExternalInput, "expense": TaskExpenseInput}
    inputs["finished-inbound"] = FinishedInboundInput
    inputs["direct-purchase"] = DirectPurchaseInput
    inputs['assembly-completion-inbound'] = AssemblyCompletionInboundInput

    def post(self, request, pk, action):
        cls = self.inputs.get(action)
        require(cls is not None, "不支持的执行操作", status=404)
        ctx = context(request)
        return item_response(execute(ctx, pk, action, validated(cls, request)))
