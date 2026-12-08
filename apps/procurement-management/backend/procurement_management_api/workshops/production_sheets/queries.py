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
    require(task, '订单不存在或不属于当前账套', status=404)
    return task


def source_lines(task, workshop):
    history = WorkshopTask.objects.filter(production_line__order_id=OuterRef('order_id')).exclude(status='cancelled')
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


def candidates(task, workshop, production_line_ids=None, *, selection_only=False, ctx=None):
    if selection_only:
        from .selection import selected_sources
        selected_sources(task, production_line_ids)
        lines = ProductionLine.objects.filter(pk__in=production_line_ids).select_related('order__disposition__bom_run_line').order_by('order__created_at', 'line_no', 'id')
    else:
        lines = source_lines(task, workshop)
    if production_line_ids is not None:
        lines = lines.filter(pk__in=production_line_ids)
    if ctx is not None:
        from ...production.queries import visible_production
        lines = lines.filter(order__in=visible_production(ctx))
        if production_line_ids is not None:
            require(set(lines.values_list('pk', flat=True)) == set(production_line_ids),
                    '生产明细不存在或无权访问', status=404)
    states, result = {}, []
    from ..issue_materials import availability
    from ..contract_coverage import arrival_summary
    for line in with_source_context(lines):
        if line.order_id not in states and line.order.status == 'draft' and line.order.disposition_id:
            states[line.order_id] = availability(line.order)
        arrival = arrival_summary(states.get(line.order_id, {}), line.pk)
        result.append({**record(line), 'productionLineId': str(line.pk),
             'productionNumber': line.order.number, 'dueDate': line.order.required_date,
             'levelPath': line.order.disposition.bom_run_line.source_level_path if line.order.disposition_id else '',
             **source_context(line, workshop), **arrival})
    from ..arrival_refresh import read_many
    projections=read_many([row['productionLineId'] for row in result])
    for row in result:
        row.update(projections.get(row['productionLineId'], {}))
    return result


def document_lines():
    return with_source_context(ProductionTaskSheetLine.objects.all(), 'production_line__')


def readable(ctx):
    from ...access.reserve_scope import linked_records
    rows = linked_records(ctx, ProductionTaskSheet.objects.filter(task__in=visible_tasks(ctx)),
        task_path='task_id', product_path='lines__production_line__order__disposition__bom_run_line__run__task_product')
    return rows.select_related('workshop', 'task').prefetch_related(
        Prefetch('lines', queryset=document_lines()))


def sheet_for(ctx, pk):
    sheet = readable(ctx).filter(pk=pk).first()
    require(sheet, '生产任务单不存在或无权访问', status=404)
    return sheet


def detail(sheet):
    from ...task_handoff.services import projection
    lines = sheet.lines.all() if 'lines' in getattr(sheet, '_prefetched_objects_cache', {}) else document_lines().filter(sheet=sheet)
    lines = list(lines)
    from ..contract_coverage import issued_arrivals
    arrivals = issued_arrivals(production_ids=[line.production_line_id for line in lines])
    from ..arrival_refresh import read_many
    arrivals.update(read_many([line.production_line_id for line in lines]))
    handoff=projection('production',sheet)
    return {**record(sheet), **handoff, 'workshopCode': sheet.workshop.code, 'workshopName': sheet.workshop.name,
            'lines': [{**record(line), **arrivals.get(str(line.production_line_id), {}), **source_context(line.production_line, sheet.workshop.code), 'schedulingHandoff':True, 'dispatchStatus':handoff['lineDispatches'].get(str(line.pk),{}).get('status','')} for line in lines]}
