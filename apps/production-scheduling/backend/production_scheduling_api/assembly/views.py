from decimal import Decimal
from rest_framework.views import APIView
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
from .queries import eligible_products


def sheet_for(ctx, pk):
    obj = AssemblySheet.objects.filter(task__in=visible_tasks(ctx), pk=pk).first()
    require(obj, "装配任务单不存在或无权访问", status=404)
    return obj


class Sheets(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        if pk:
            return item_response(services.detail(sheet_for(ctx, pk)))
        query = AssemblySheet.objects.filter(task__in=visible_tasks(ctx))
        for key, field in [("taskId", "task_id"), ("status", "status")]:
            if request.query_params.get(key):
                query = query.filter(**{field: request.query_params[key]})
        return page_response(request, query, services.detail)

    def post(self, request, pk=None):
        ctx, data = context(request), validated(serializers.Save, request)
        ctx.require_business()
        task = visible_tasks(ctx).filter(pk=data["taskId"]).first()
        require(task, "订单不存在或无权访问", status=404)
        return item_response(execute(ctx, task.ledger_id, f"assembly-save:{pk or task.pk}", data, lambda: services.save(ctx, visible_tasks(ctx).get(pk=task.pk), data, sheet_for(ctx, pk) if pk else None)))


class Dispatch(APIView):
    def post(self, request, pk):
        ctx, data = context(request), validated(serializers.Dispatch, request)
        ctx.require_business()
        obj = sheet_for(ctx, pk)
        from ..access.permissions import require_task_writer
        require_task_writer(ctx, obj.task)
        from ..workshops.material_refresh import refresh
        from ..bom.disposition_services import disposition_source
        from .materials import direct_materials
        keys = ['bom:'+disposition_source(material) for line in obj.lines.select_related('target__task_product')
            for material in direct_materials(line.target)[1]]
        refresh(obj.task, data['operationId'], keys)
        return item_response(execute(ctx, obj.ledger_id, f"assembly-dispatch:{pk}", data, lambda: services.dispatch(ctx, sheet_for(ctx, pk), data)))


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


class Targets(APIView):
    def get(self, request):
        ctx = context(request)
        query = eligible_products(ctx, ledger_id=None,
            task_id=request.query_params.get('taskId'))

        def project(product):
            from .kitting import ready_quantity
            from .models import AssemblyTarget
            children = list(product.assembly_targets.all())
            from .requirements import target_requirement
            targets = []
            for target in children:
                totals = services.totals(target)
                if Decimal(totals['requiredQuantity']) > 0:
                    targets.append({**record(target), **totals})
            if not children:
                requirement = target_requirement(product)
                if requirement['required']:
                    targets = [{"taskProductId": str(product.pk), "splitKey": "", "name": product.item_name, "itemCode": product.item_code, "model": product.model, "unit": product.unit, "requiredQuantity": str(requirement['requiredQuantity']), "available": str(requirement['requiredQuantity']), "allocated": "0", "assembled": "0"}]
            for target in targets:
                model = next((t for t in children if str(t.pk) == target.get('id')), None)
                model = model or AssemblyTarget(task_product=product, split_key='', required_quantity=product.quantity)
                ready, reasons = ready_quantity(model)
                target.update(readyQuantity=str(ready), readyReasons=reasons)
            return {**record(product), "orderNumber": product.task.number, "orderName": product.task.title, "taskVersion": str(product.task.row_version), "targets": targets}
        rows = [project(product) for product in query.select_related("task").prefetch_related("assembly_targets")]
        return page_response(request, [row for row in rows if row["targets"]], lambda row: row)
