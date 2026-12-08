from decimal import Decimal
from rest_framework.views import APIView
from rest_framework import serializers as fields
from django.utils import timezone
from ..access.queries import context
from ..access.permissions import visible_tasks
from ..shared.views import validated, item_response, page_response
from ..shared.errors import require
from ..shared.services import find
from ..shared.serializers import record
from ..workshops.commands import execute
from ..workshops.serializers import Command
from .models import AssemblySheet
from . import services, serializers
from .queries import eligible_products, readable_sheets


def sheet_for(ctx, pk):
    obj = readable_sheets(ctx).filter(pk=pk).first()
    require(obj, "装配任务单不存在或无权访问", status=404)
    return obj


class Sheets(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        if pk:
            return item_response(services.detail(sheet_for(ctx, pk)))
        query = readable_sheets(ctx)
        for key, field in [("ledgerId", "ledger_id"), ("taskId", "task_id"), ("status", "status")]:
            if request.query_params.get(key):
                query = query.filter(**{field: request.query_params[key]})
        return page_response(request, query, services.detail)

    def post(self, request, pk=None):
        ctx, data = context(request), validated(serializers.Save, request)
        ctx.require_business()
        task = visible_tasks(ctx).filter(pk=data["taskId"]).first()
        require(task, "订单不存在或无权访问", status=404)
        return item_response(execute(ctx, task.ledger_id, f"assembly-save:{pk or task.pk}", data, lambda: services.save(ctx, visible_tasks(ctx).get(pk=task.pk), data, sheet_for(ctx, pk) if pk else None)))


class Export(APIView):
    def get(self, request, pk):
        from ..documents.production_excel import assembly_document, export_response
        return export_response(assembly_document(sheet_for(context(request), pk)))


class WarehouseDispatch(APIView):
    def post(self, request, pk):
        from . import warehouse_dispatch
        from ..workshops.models import WorkshopCommand
        ctx, data = context(request), validated(Command, request)
        ctx.require_business()
        obj = sheet_for(ctx, pk)
        binding = None
        if not WorkshopCommand.objects.filter(ledger_id=obj.ledger_id, operation_id=data['operationId']).exists():
            binding = warehouse_dispatch.prepare(ctx, obj)
        return item_response(execute(ctx, obj.ledger_id, f'assembly-warehouse-dispatch:{pk}', data,
            lambda: warehouse_dispatch.dispatch(ctx, sheet_for(ctx, pk), data, binding=binding)))


class TargetQuery(fields.Serializer):
    ledgerId = fields.UUIDField(required=False)
    taskId = fields.UUIDField(required=False)
    taskProductId = fields.UUIDField(required=False)
    splitKey = fields.CharField(required=False, allow_blank=True, default='', max_length=128)
    includeMaterialStatus = fields.BooleanField(required=False, default=True)


def target_query(request):
    query = TargetQuery(data=request.query_params)
    query.is_valid(raise_exception=True)
    return query.validated_data


class Targets(APIView):
    def get(self, request):
        from ..production.read_scope import production_read_scope
        from .read_model import candidates, project
        ctx = context(request)
        data = target_query(request)
        include = data['includeMaterialStatus']
        require(include or data.get('taskId'), '轻量候选读取必须指定订单', code='TASK_REQUIRED')
        query = eligible_products(ctx, ledger_id=data.get('ledgerId'), task_id=data.get('taskId'))
        with production_read_scope():
            return page_response(request, candidates(query, include_source=include),
                lambda product: project(product, include_material_status=include))


class TargetStatus(APIView):
    def get(self, request):
        from ..production.read_scope import production_read_scope
        from ..workshops.feeding_services import _confirmed_run
        from .read_model import candidates
        from .kitting import ready_quantity
        from .materials import arrival_preview
        data, ctx = target_query(request), context(request)
        require(data.get('taskId') and data.get('taskProductId'), '请指定订单和产品')
        query = eligible_products(ctx, ledger_id=data.get('ledgerId'), task_id=data['taskId']).filter(pk=data['taskProductId'])
        with production_read_scope():
            products = candidates(query)
            product = products[0] if products else None
            require(product, '装配来源不存在、无需装配或无权访问', status=404)
            target = next((t for t in product._read_candidate_targets if t.split_key == data['splitKey']), None)
            require(target, '装配来源不存在或无需装配', status=404)
            run = _confirmed_run(product, target.split_key)
            result = dict(taskId=str(product.task_id), taskProductId=str(product.pk), splitKey=target.split_key,
                taskVersion=str(product.task.row_version), bomRunId=str(run.pk) if run else None,
                bomRunVersion=str(run.row_version) if run else None, computedAt=timezone.now().isoformat(),
                materialStatus='unavailable', materialStatusReason='缺少有效的已确认 BOM，暂无法计算齐套及预计到料',
                readyQuantity=None, readyReasons=[], arrivalDate=None, arrivalState='unknown')
            if run and not run.missing_bom:
                ready, reasons = ready_quantity(target)
                result.update(materialStatus='complete', materialStatusReason='', readyQuantity=str(ready), readyReasons=reasons)
                arrival = arrival_preview(target, services.totals(target)['available'])
                result.update({k: v for k, v in arrival.items() if k != 'arrivalBasis'})
                if not arrival:
                    result['arrivalReason'] = '当前来源不提供合同预计到料，请按实际情况填写'
            return item_response(result)
