"""Issue ordered workshop blocks and explicitly convert untouched legacy jobs."""
from itertools import groupby
from django.utils import timezone
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.services import touch
from ..audit.services import log
from .models import Workshop, WorkshopTask, ProductionAllocation
from .process_routes import check_routes, freeze_steps, issue_context, assembly_route


def create_tasks(ctx, order, routes):
    from .task_services import next_sequence
    codes = {step['workshopCode'] for route in routes for step in route['steps']}
    workshops = {x.code: x for x in Workshop.objects.filter(ledger_id=order.ledger_id, code__in=codes)}
    require(codes <= set(workshops), '基础车间尚未就绪，请完成生产排程数据库升级', code='BASE_WORKSHOPS_NOT_READY', status=503)
    lines = {str(x.pk): x for x in order.lines.all()}
    product = order.disposition.bom_run_line.run.task_product
    tasks = []
    for route in routes:
        line, predecessor = lines[route['lineId']], None
        for segment, (code, values) in enumerate(groupby(route['steps'], key=lambda x: x['workshopCode'])):
            steps, workshop = list(values), workshops[code]
            task = WorkshopTask.objects.create(ledger_id=order.ledger_id, workshop=workshop,
                procurement_task=order.task, production_line=line, predecessor=predecessor,
                item_name=line.item_name, item_code=line.item_code, unit=line.unit, quantity=line.quantity,
                scheduling_mode='operation', route_segment=segment, required_date=order.required_date,
                issued_at=timezone.now(), sequence=next_sequence(workshop), created_by_user_id=ctx.user_id)
            freeze_steps(ctx, task, route, steps)
            ProductionAllocation.objects.create(ledger_id=order.ledger_id, workshop_task=task,
                task_product=product, quantity=line.quantity, created_by_user_id=ctx.user_id)
            predecessor = task
            tasks.append(task)
            log(ctx, task, 'issue_process_route')
    return tasks


def issue(ctx, order, data):
    ids = list(order.lines.exclude(item=None).values_list('item_id', flat=True))
    list(Item.objects.select_for_update().filter(pk__in=ids).order_by('pk'))
    routes = check_routes(order, data)
    from .issue_materials import require_ready, require_assignment
    materials = require_ready(order)
    tasks = create_tasks(ctx, order, routes)
    from .feeding_services import attach_all
    attach_all(ctx, tasks, data.get('feedingPlan', []))
    require_assignment(materials, tasks)
    order.progress_authority, order.status = 'local', 'issued'
    touch(order, ctx)
    touch(order.task, ctx)
    return {'id': str(order.pk), 'version': str(order.row_version), 'taskIds': [str(x.pk) for x in tasks]}


def conversion_tasks(task):
    if task.production_line_id:
        return WorkshopTask.objects.filter(production_line__order_id=task.production_line.order_id).exclude(status='cancelled')
    return WorkshopTask.objects.filter(assembly_line__sheet_id=task.assembly_line.sheet_id).exclude(status='cancelled')


def conversion_block_reason(task):
    if task.scheduling_mode != 'legacy':
        return '当前任务已采用逐工序排产'
    rows = conversion_tasks(task)
    if rows.exclude(scheduling_mode='legacy').exists():
        return '关联执行链已包含逐工序任务，不能重复转换'
    if rows.filter(reports__isnull=False).exists() or rows.filter(handoffs__isnull=False).exists():
        return '关联执行链已有报工或交接记录，保留历史计算口径'
    if rows.filter(production_line__qualified_quantity__gt=0).exists() or rows.filter(completed_quantity__gt=0).exists():
        return '关联执行链已有生产完成或合格入库事实，保留历史计算口径'
    if rows.filter(warehouse_requests__isnull=False).exists():
        return '关联执行链已关联仓储生产来源，保留历史任务身份及计算口径'
    if rows.filter(feeding_lines__isnull=False).exists():
        return '关联执行链已关联生产领料，保留历史任务身份及计算口径'
    return ''


def can_convert(task):
    return not conversion_block_reason(task)


def conversion_context(task):
    if task.production_line_id:
        return issue_context(task.production_line.order)
    from .process_catalog import definitions
    catalog = definitions()
    routes = [dict(assembly_route(x.assembly_line.target, catalog=catalog), lineId=str(x.assembly_line_id),
        itemCode=x.item_code, itemName=x.item_name, quantity=str(x.quantity)) for x in conversion_tasks(task)]
    from ..shared.services import signature
    from .process_catalog import options
    return {'processes': options(catalog=catalog, workshop='assembly'), 'routes': routes, 'routeSignature': signature(routes)}


def convert(ctx, task, data):
    from .task_services import require_execution
    from ..shared.services import check_version
    require_execution(ctx, task)
    check_version(task, data['expectedVersion'])
    reason = conversion_block_reason(task)
    require(not reason, reason, code='EXECUTION_LOCKED', status=409)
    rows = list(conversion_tasks(task).select_for_update().order_by('route_segment', 'created_at', 'id'))
    item_codes = [row.item_code for row in rows]
    list(Item.objects.select_for_update().filter(code__in=item_codes).order_by('pk'))
    current = conversion_context(task)
    require(current['routeSignature'] == data['routeSignature'], '工艺来源已变化，请重新核对', code='PROCESS_SOURCE_CHANGED', status=409)
    if task.production_line_id:
        order = task.production_line.order
        list(Item.objects.select_for_update().filter(pk__in=order.lines.values('item_id')).order_by('pk'))
        routes = check_routes(order, data)
        # Archive old identities so attachments/audits keep pointing to history.
        for old in rows:
            old.status = 'cancelled'
            touch(old, ctx)
        new = create_tasks(ctx, order, routes)
        from .production_sheets.models import ProductionSheetExecution
        from collections import defaultdict
        owners = defaultdict(set)
        links = ProductionSheetExecution.objects.filter(task_id__in=[row.pk for row in rows])
        for line_id, source_id, workshop_id in links.values_list(
                'line_id', 'task__production_line_id', 'task__workshop_id'):
            owners[source_id, workshop_id].add(line_id)
        replacement_links = []
        for row in new:
            lines = owners[row.production_line_id, row.workshop_id]
            if len(lines) == 1:
                replacement_links.append(ProductionSheetExecution(line_id=next(iter(lines)), task=row))
        ProductionSheetExecution.objects.bulk_create(replacement_links)
        touch(order, ctx)
    else:
        supplied = data.get('routes', [])
        from .process_catalog import validate_codes
        selected = {str(route['lineId']): route['steps'] for route in supplied}
        require(len(selected) == len(supplied) and not set(selected) - {str(row.assembly_line_id) for row in rows}, '装配路线明细重复或不属于当前任务单')
        from .process_catalog import definitions
        catalog = definitions()
        new = rows
        for row in rows:
            route = assembly_route(row.assembly_line.target, selected.get(str(row.assembly_line_id)), catalog=catalog)
            require(route['canIssue'], '装配工艺单位与任务不一致，请核对工艺与工时配置', code='PROCESS_UNIT_MISMATCH')
            freeze_steps(ctx, row, route, route['steps'])
            touch(row, ctx)
    log(ctx, task, 'convert_process_scheduling', {'taskIds': [str(x.pk) for x in new]})
    return {'taskIds': [str(x.pk) for x in new], 'id': str(new[0].pk)}
