"""Keep group issuance atomic while retaining each source's route and material gates."""
from ...access.permissions import require_task_writer
from ...production.models import ProductionOrder
from ...production.queries import production_detail
from ...shared.errors import DomainError, require
from ...shared.services import check_version, touch
from ..models import WorkshopTask
from ..production_sheets.models import ProductionTaskSheet, ProductionSheetExecution
from django.utils import timezone


def require_access(ctx, sheet):
    ctx.require_business()
    require_task_writer(ctx, sheet.task)
    require(sheet.ledger.enabled and sheet.workshop.ledger_id == sheet.ledger_id,
            '账套或车间已失效', status=409)


def selected_orders(sheet, line_ids):
    ids = {str(value) for value in line_ids}
    require(len(ids) == len(line_ids), '生产明细重复')
    lines = list(sheet.lines.filter(production_line_id__in=ids).select_related('production_line__order'))
    require(len(lines) == len(ids), '所选明细不属于当前完整任务单，请刷新后核对',
            code='PRODUCTION_GROUP_SCOPE_CHANGED', status=409)
    for row in lines:
        line = row.production_line
        require(line.ledger_id == sheet.ledger_id and line.order.ledger_id == sheet.ledger_id
                and line.order.task_id == sheet.task_id, '生产来源不属于当前订单或账套', status=409)
    return ProductionOrder.objects.filter(pk__in={row.production_line.order_id for row in lines}).select_related(
        'disposition__bom_run_line__run__task_product').order_by('pk')


def require_draft(order):
    require(order.status == 'draft' and not order.external_revision,
            f'生产单 {order.number} 已下发或来源已变化，请刷新后重新选择',
            code='EXECUTION_LOCKED', status=409)
    require(order.disposition_id, f'生产单 {order.number} 缺少有效的 BOM 生产来源，请先核对',
            code='PRODUCTION_MATERIALS_NOT_READY', status=409)


def context(ctx, sheet, line_ids):
    require_access(ctx, sheet)
    sources = []
    for order in selected_orders(sheet, line_ids).prefetch_related('lines'):
        require_draft(order)
        sources.append(production_detail(order, ctx))
    require(sources, '当前分组没有待下达的生产来源', status=409)
    selected = {str(value) for value in line_ids}
    return {'sheetId': str(sheet.pk), 'sheetVersion': str(sheet.row_version),
            'workshop': sheet.workshop.code, 'orderNumber': sheet.order_number,
            'productionLineIds': sorted(selected), 'sources': sources,
            'additionalLineIds': [line['id'] for source in sources for line in source['lines']
                                  if line['id'] not in selected]}


def refresh_materials(sheet, operation_id, orders):
    from ...bom.material_requirements import production_inputs
    from ...bom.disposition_services import disposition_source
    from ..material_refresh import refresh
    keys = set()
    for order in orders:
        _, _, materials = production_inputs(order)
        keys.update('bom:' + disposition_source(line) for line in materials)
    refresh(sheet.task, operation_id, sorted(keys))


def issue(ctx, sheet, data):
    from ...tasks.models import ProductionSource
    from ...tasks.mutation_guards import require_mutable
    from ..process_routes import check_routes
    from ..task_services import issue as issue_source

    ProductionSource.objects.select_for_update().get(pk=sheet.task_id)
    sheet = ProductionTaskSheet.objects.select_for_update().select_related('task', 'ledger', 'workshop').get(pk=sheet.pk)
    require_access(ctx, sheet)
    require_mutable(task=sheet.task)
    check_version(sheet, data['expectedVersion'])
    orders = list(selected_orders(sheet, data['productionLineIds']).select_for_update(of=('self',)))
    selections = {str(row['sourceId']): row for row in data['sources']}
    require(len(selections) == len(data['sources']), '来源生产单重复')
    require(set(selections) == {str(order.pk) for order in orders},
            '本次下达必须包含所选明细的完整来源生产单，请重新核对',
            code='PRODUCTION_GROUP_SCOPE_CHANGED', status=409)
    # Check every source before creating any execution. The ledger command
    # transaction also rolls back jobs, feeding plans, publications and audit.
    for order in orders:
        require_draft(order)
        choice = selections[str(order.pk)]
        check_version(order, choice['expectedVersion'])
        routes = check_routes(order, choice)
        require(any(step['workshopCode'] == sheet.workshop.code for route in routes for step in route['steps']),
                f'生产单 {order.number} 的实际工艺不经过当前车间，请切换车间核对',
                code='PRODUCTION_WORKSHOP_MISMATCH', status=409)
    results = []
    for order in orders:
        try:
            results.append(issue_source(ctx, order, selections[str(order.pk)]))
        except DomainError as error:
            raise DomainError(f'生产单 {order.number} 下达失败：{error}；本批次未下达',
                              code=error.code, status=error.status,
                              detail={'sourceId': str(order.pk), 'sourceNumber': order.number,
                                      'cause': error.detail}) from error
    task_ids = [task_id for result in results for task_id in result['taskIds']]
    lines = {row.production_line_id: row for row in sheet.lines.all()}
    executions = list(WorkshopTask.objects.filter(pk__in=task_ids, workshop_id=sheet.workshop_id,
                                                   production_line_id__in=lines))
    covered = {str(task.production_line_id) for task in executions}
    require({str(pk) for pk in data['productionLineIds']} <= covered,
            '所选明细须经过任务单对应车间', code='PRODUCTION_WORKSHOP_MISMATCH', status=409)
    ProductionSheetExecution.objects.bulk_create([
        ProductionSheetExecution(line=lines[task.production_line_id], task=task)
        for task in executions
    ])
    if not sheet.lines.filter(issued_executions__isnull=True).exists():
        sheet.issued_at = timezone.now()
    touch(sheet, ctx)
    return {'sheetId': str(sheet.pk), 'sourceCount': len(results), 'sources': results,
            'taskIds': task_ids, 'sheetVersion': str(sheet.row_version),
            'issuedAt': sheet.issued_at.isoformat() if sheet.issued_at else None}
