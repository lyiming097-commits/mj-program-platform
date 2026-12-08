from ...access.permissions import require_task_writer
from ...audit.services import log
from ...shared.errors import require
from ...shared.services import check_version, number, touch
from ...tasks.models import ProductionSource
from ...tasks.mutation_guards import require_mutable
from ..models import Workshop
from .models import ProductionTaskSheet, ProductionTaskSheetLine
from .queries import source_lines, detail


def save(ctx, task, data, sheet=None):
    ctx.require_business()
    task = ProductionSource.objects.select_for_update().get(pk=task.pk)
    require_mutable(task=task)
    require_task_writer(ctx, task)
    if sheet:
        sheet = ProductionTaskSheet.objects.select_for_update().select_related('workshop').get(pk=sheet.pk)
        require(sheet.task_id == task.pk and sheet.workshop.code == data['workshop'], '不能更换单据的订单或车间')
        require(not sheet.issued_at and not sheet.lines.filter(issued_executions__isnull=False).exists(),
                '任务单已有下达明细，不能修改单据快照', code='EXECUTION_LOCKED', status=409)
    check_version(sheet or task, data['expectedVersion'])
    workshop = Workshop.objects.filter(ledger_id=task.ledger_id, code=data['workshop']).first()
    require(workshop, '当前账套尚未配置该车间')
    leader, compiler = ctx.employee(data['leaderUserId']), ctx.employee(data['compilerUserId'])
    sources = {row.pk: row for row in source_lines(task, data['workshop'])}
    ids = [row['productionLineId'] for row in data['lines']]
    require(len(ids) == len(set(ids)), '生产明细不能重复选择')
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
            production_number=source.order.number, level_path=row['levelPath'], arrival_date=row['arrivalDate'],
            due_date=row['dueDate'], remark=row['remark'], created_by_user_id=ctx.user_id)
    log(ctx, sheet, 'save_production_task_sheet')
    sheet._prefetched_objects_cache = {}
    return detail(sheet)
