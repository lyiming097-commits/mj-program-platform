from ...access.permissions import require_task_writer
from ...audit.services import log
from ...shared.errors import require
from ...shared.services import check_version, number, touch
from ...tasks.models import ProcurementTask
from ...tasks.mutation_guards import require_mutable
from ..models import Workshop
from .models import ProductionTaskSheet, ProductionTaskSheetLine
from .queries import source_lines, detail


def save(ctx, task, data, sheet=None, *, workshop_name=None):
    ctx.require_business()
    task = ProcurementTask.objects.select_for_update().get(pk=task.pk)
    require_mutable(task=task)
    require_task_writer(ctx, task)
    historical_dates = {row.production_line_id:row.arrival_date for row in sheet.lines.all()} if sheet else {}
    if sheet:
        from ...task_handoff.services import require_editable
        require_editable('production', sheet)
        require(sheet.task_id == task.pk and sheet.workshop.code == data['workshop'], '不能更换单据的订单或车间')
    check_version(sheet or task, data['expectedVersion'])
    workshop = Workshop.objects.filter(ledger_id=task.ledger_id, code=data['workshop']).first()
    if not workshop and workshop_name:
        from ...task_handoff.workshops import reference
        workshop = reference(task.ledger_id, data['workshop'], ctx, workshop_name)
    require(workshop, '当前账套尚未配置该车间')
    leader, compiler = ctx.employee(data['leaderUserId']), ctx.employee(data['compilerUserId'])
    ids = [row['productionLineId'] for row in data['lines']]
    require(len(ids) == len(set(ids)), '生产明细不能重复选择')
    from ...production.queries import visible_production
    from ...production.models import ProductionLine
    visible_ids = set(ProductionLine.objects.filter(pk__in=ids, order__in=visible_production(ctx)).values_list('pk', flat=True))
    require(visible_ids == set(ids), '生产明细不存在或无权访问', status=404)
    if data.get('selectionOnly'):
        from .selection import selected_sources
        sources = {row.pk: row for row in selected_sources(task, ids)}
    else:
        sources = {row.pk: row for row in source_lines(task, data['workshop'])}
        require(not any(sources[pk].order.progress_authority=='scheduling' for pk in ids if pk in sources),'已接入生产排程的生产明细在采购只读显示',code='EXTERNAL_EXECUTION_READ_ONLY',status=409)
    require(all(pk in sources for pk in ids), '明细必须是本订单的未下发生产草稿，或当前车间的有效生产明细，请刷新后重试', status=409)
    sheet = sheet or ProductionTaskSheet(ledger_id=task.ledger_id, task=task, workshop=workshop,
        number=number('X'), created_by_user_id=ctx.user_id)
    for key, field in [('documentDate', 'document_date'), ('contractName', 'contract_name'),
                       ('orderNumber', 'order_number'), ('leaderUserId', 'leader_user_id'),
                       ('compilerUserId', 'compiler_user_id'), ('taskType', 'task_type'), ('purposes', 'purposes'), ('notes', 'notes')]:
        setattr(sheet, field, data[key])
    sheet.leader_name, sheet.compiler_name = leader['name'], compiler['name']
    if sheet._state.adding:
        sheet.save()
    else:
        sheet.lines.all().delete()
        touch(sheet, ctx)
    for index, row in enumerate(data['lines'], 1):
        source = sources[row['productionLineId']]
        ProductionTaskSheetLine.objects.create(ledger_id=task.ledger_id, sheet=sheet, production_line=source,
            line_no=index, item=source.item, item_code=source.item_code, item_name=source.item_name,
            model=source.model, brand=source.brand, unit=source.unit, quantity=source.quantity,
            production_number=source.order.number, level_path=row['levelPath'], arrival_date=historical_dates.get(source.pk),
            due_date=row['dueDate'], remark=row['remark'], created_by_user_id=ctx.user_id)
    log(ctx, sheet, 'save_production_task_sheet')
    sheet._prefetched_objects_cache = {}
    return detail(sheet)
