from decimal import Decimal
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..shared.errors import require
from ..shared.services import check_version, touch, find, number
from ..shared.serializers import record
from ..audit.services import log
from ..tasks.models import SourceProduct
from ..workshops.models import WorkshopResource, WorkshopTask, ProductionAllocation
from ..workshops.task_services import next_sequence
from .models import AssemblySheet, AssemblySheetLine, AssemblyTarget
from .requirements import target_requirement


def require_editor(ctx, task):
    from ..tasks.execution_modes import require_product_flow
    require_product_flow(task)
    from ..tasks.models import ProductionSource
    ProductionSource.objects.select_for_update().get(pk=task.pk)
    from ..tasks.mutation_guards import require_mutable
    require_mutable(task=task)
    ctx.require_business()
    require(visible_tasks(ctx).filter(pk=task.pk).exists(), "订单不存在或无权访问", status=404)
    require(task.received_at and task.status in ("received", "running", "partially_received"), "仅执行中的订单允许编制或下发装配任务单")
    require_task_writer(ctx, task)


def totals(target):
    from ..workshops.receipt_progress import completed_quantity
    lines = target.sheet_lines.filter(sheet__status="issued")
    allocated = sum((x.quantity for x in lines), Decimal(0))
    assembled = target.completed_before_first_issue + sum((completed_quantity(t) for line in lines for t in line.workshop_tasks.prefetch_related('warehouse_requests') if t.status != 'cancelled'), Decimal(0))
    assembled = max(assembled, target.manual_completed_quantity)
    required = target_requirement(target.task_product, target,
        committed_quantity=max(target.completed_before_first_issue + allocated, assembled))['requiredQuantity']
    available = max(Decimal(0), required - max(target.completed_before_first_issue + allocated, assembled))
    return {"requiredQuantity": str(required), "allocated": str(allocated), "assembled": str(assembled), "available": str(available)}


def target_for(ctx, task, row):
    product = find(SourceProduct, row["taskProductId"], ledger_id=task.ledger_id)
    require(product.task_id == task.pk, "请选择本订单需要装配的自制产品")
    from ..tasks.receipts import require_product_received
    require_product_received(product)
    from ..tasks.execution_modes import require_product_flow
    require_product_flow(product)
    require(row["splitKey"] or not product.assembly_targets.exclude(split_key="").exists(), "历史执行项请分别办理")
    target = product.assembly_targets.filter(split_key=row["splitKey"]).first()
    required = Decimal(totals(target)['requiredQuantity']) if target else target_requirement(product)['requiredQuantity']
    require(required > 0, '当前产品采用成品入库或成品采购，无需装配',
            code='ASSEMBLY_NOT_REQUIRED', status=409)
    if not target:
        require(not row["splitKey"], "历史执行项不存在，不能创建新的执行子项")
        target = AssemblyTarget.objects.create(ledger_id=task.ledger_id, task_product=product, name=product.item_name, item_code=product.item_code, model=product.model, unit=product.unit, required_quantity=product.quantity, created_by_user_id=ctx.user_id)
    return target


def validate_lines(sheet, lines):
    for line in lines:
        require(line.quantity <= Decimal(totals(line.target)["available"]), "任务数量已变化，装配下发额度不足", code="ASSEMBLY_QUOTA_EXCEEDED", status=409)


def save(ctx, task, data, sheet=None):
    require_editor(ctx, task)
    if sheet:
        require(sheet.task_id == task.pk, "装配单不属于当前订单")
        check_version(sheet, data["expectedVersion"])
        require(sheet.status == "draft", "已下发装配单不能编辑", status=409)
    else:
        check_version(task, data["expectedVersion"])
    group = find(WorkshopResource, data["groupId"], ledger_id=task.ledger_id)
    require(group.workshop.code == "assembly" and group.enabled, "请选择已配置产能并启用的装配小组")
    leader, compiler = ctx.employee(data["leaderUserId"]), ctx.employee(data["compilerUserId"])
    targets, seen = [], set()
    for row in data["lines"]:
        target = target_for(ctx, task, row)
        require(target.pk not in seen, "装配单产品重复")
        seen.add(target.pk)
        require(row["quantity"] <= Decimal(totals(target)["available"]), "装配可下发数量不足", code="ASSEMBLY_QUOTA_EXCEEDED", status=409)
        targets.append((row, target))
    sheet = sheet or AssemblySheet(ledger_id=task.ledger_id, task=task, number=number("X"), created_by_user_id=ctx.user_id)
    sheet.notes = data.get('notes', '')
    for key, field in [("documentDate", "document_date"), ("taskType", "task_type"), ("purposes", "purposes"), ("contractName", "contract_name"), ("orderNumber", "order_number"), ("leaderUserId", "leader_user_id"), ("compilerUserId", "compiler_user_id")]:
        setattr(sheet, field, data[key])
    sheet.group, sheet.leader_name, sheet.compiler_name = group, leader.get("name", data["leaderUserId"]), compiler.get("name", data["compilerUserId"])
    if sheet._state.adding:
        sheet.save()
    else:
        sheet.lines.all().delete()
        touch(sheet, ctx)
    for row, target in targets:
        AssemblySheetLine.objects.create(ledger_id=task.ledger_id, sheet=sheet, target=target, quantity=row["quantity"], due_date=row["dueDate"], level_path=row.get('levelPath', ''), arrival_date=row.get('arrivalDate'), production_number=row.get('productionNumber', ''), remark=row.get('remark', ''), specification_snapshot={"name": target.name, "code": target.item_code, "model": target.model, "unit": target.unit, "splitKey": target.split_key}, created_by_user_id=ctx.user_id)
    touch(task, ctx)
    log(ctx, sheet, "save_assembly")
    return detail(sheet)


def detail(sheet):
    from .warehouse_dispatch import projection as warehouse_projection
    from .materials import feeding_candidates, material_rows, availability
    from ..workshops.process_routes import assembly_context
    lines = list(sheet.lines.select_related('target__task_product'))
    return {**record(sheet), **(assembly_context(sheet) if sheet.status == 'draft' else {}), "groupName": sheet.group.name if sheet.group_id else "待配置", "lines": [record(x) for x in lines],
        'warehouseDispatch': warehouse_projection(sheet),
        **({'materialAvailability': availability(sheet)} if sheet.status == 'draft' else {}),
        'feedingMaterials':[row for line in lines for row in material_rows(line)],
        'feedingCandidates':[row for line in lines for row in feeding_candidates(line)]}


def dispatch(ctx, sheet, data):
    require_editor(ctx, sheet.task)
    check_version(sheet, data["expectedVersion"])
    require(sheet.status == "draft", "装配任务单已下发", status=409)
    require(sheet.group_id and sheet.group.enabled, "请选择有效装配小组")
    ctx.employee(sheet.leader_user_id)
    ctx.employee(sheet.compiler_user_id)
    lines = list(sheet.lines.select_related("target__task_product"))
    require(lines, "任务单没有产品明细")
    validate_lines(sheet, lines)
    from ..catalogs.models import Item
    from ..workshops.process_routes import assembly_context
    list(Item.objects.select_for_update().filter(code__in=[line.target.item_code for line in lines]).order_by('pk'))
    routing = assembly_context(sheet)
    require(data.get('routeSignature') == routing['routeSignature'], '装配工艺或工时已变化，请重新读取并确认', code='PROCESS_SOURCE_CHANGED', status=409)
    require(all(row['canIssue'] for row in routing['routes']), '装配工艺单位与任务不一致，请进入工艺与工时核对后重新保存', code='PROCESS_UNIT_MISMATCH')
    from .materials import require_ready
    require_ready(sheet)
    routes = {row['lineId']: row for row in routing['routes']}
    workshop = sheet.group.workshop
    for line in lines:
        target = line.target
        task = WorkshopTask.objects.create(ledger_id=sheet.ledger_id, workshop=workshop, procurement_task=sheet.task, assembly_line=line, item_name=target.name, item_code=target.item_code, unit=target.unit, quantity=line.quantity,  required_date=line.due_date, issued_at=timezone.now(), sequence=next_sequence(workshop), created_by_user_id=ctx.user_id)
        from ..workshops.process_routes import freeze_steps
        route = routes[str(line.pk)]
        freeze_steps(ctx, task, route, route['steps'])
        ProductionAllocation.objects.create(ledger_id=sheet.ledger_id, workshop_task=task, task_product=target.task_product, quantity=line.quantity, created_by_user_id=ctx.user_id)
    sheet.status, sheet.issued_at, sheet.issued_by_user_id = "issued", timezone.now(), ctx.user_id
    from ..workshops.feeding_services import attach_all
    attach_all(ctx, list(WorkshopTask.objects.filter(assembly_line__sheet=sheet)), data.get('feedingPlan', []))
    from .materials import require_assignments
    require_assignments(list(WorkshopTask.objects.filter(assembly_line__sheet=sheet)))
    sheet.recipient_snapshot = {"workshop": workshop.name, "group": sheet.group.name, "leaderUserId": sheet.leader_user_id, "leaderName": sheet.leader_name}
    touch(sheet, ctx)
    touch(sheet.task, ctx)
    log(ctx, sheet, "dispatch_assembly")
    return detail(sheet)
