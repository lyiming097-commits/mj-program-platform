from ...access.permissions import visible_tasks
from ...production.models import ProductionLine
from django.db.models import Exists, OuterRef, Q, Prefetch
from ..models import WorkshopTask
from ...shared.errors import require
from ...shared.serializers import record
from .models import ProductionTaskSheet, ProductionTaskSheetLine
from .source_context import source_context, with_source_context


def task_for(ctx, task_id, ledger_id):
    query = visible_tasks(ctx).filter(pk=task_id, ledger__enabled=True)
    if ledger_id:
        query = query.filter(ledger_id=ledger_id)
    task = query.select_related('ledger').first()
    require(task, '订单不存在或单据归属不匹配', status=404)
    return task


def source_lines(task, workshop):
    history = WorkshopTask.objects.filter(production_line__order_id=OuterRef('order_id'))
    executions = WorkshopTask.objects.filter(production_line_id=OuterRef('pk'),
        workshop__code=workshop, workshop__ledger_id=task.ledger_id,
        ledger_id=task.ledger_id, procurement_task=task).exclude(status='cancelled')
    # Printing a fresh draft does not assign its process route or issue execution.
    # Historical/external executions must still match their actual workshop.
    draft = (Q(order__status='draft', order__external_revision__isnull=True)
             & ~Q(order__progress_authority='local') & ~Exists(history))
    return ProductionLine.objects.filter(ledger_id=task.ledger_id, order__ledger_id=task.ledger_id,
        order__task=task).filter(draft | Exists(executions)).exclude(order__status='cancelled').select_related(
        'order__disposition__bom_run_line').order_by('order__created_at', 'line_no', 'id')


def candidates(task, workshop, production_line_ids=None):
    lines = source_lines(task, workshop)
    if production_line_ids is not None:
        lines = lines.filter(pk__in=production_line_ids)
    return [{**record(line), 'productionLineId': str(line.pk),
             'productionNumber': line.order.number, 'dueDate': line.order.required_date,
             'levelPath': line.order.disposition.bom_run_line.source_level_path if line.order.disposition_id else '',
             **source_context(line, workshop)}
            for line in with_source_context(lines)]


def document_lines():
    return with_source_context(ProductionTaskSheetLine.objects.prefetch_related('issued_executions'), 'production_line__')


def readable(ctx):
    return ProductionTaskSheet.objects.filter(task__in=visible_tasks(ctx)).select_related('workshop', 'task').prefetch_related(
        Prefetch('lines', queryset=document_lines()))


def sheet_for(ctx, pk):
    sheet = readable(ctx).filter(pk=pk).first()
    require(sheet, '生产任务单不存在或无权访问', status=404)
    return sheet


def detail(sheet):
    lines = sheet.lines.all() if 'lines' in getattr(sheet, '_prefetched_objects_cache', {}) else document_lines().filter(sheet=sheet)
    lines = list(lines)
    return {**record(sheet), 'hasIssuedLines': any(line.issued_executions.all() for line in lines), 'workshopCode': sheet.workshop.code, 'workshopName': sheet.workshop.name,
            'lines': [{**record(line), **source_context(line.production_line, sheet.workshop.code)} for line in lines]}
