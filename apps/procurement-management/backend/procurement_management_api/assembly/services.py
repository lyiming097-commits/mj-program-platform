from decimal import Decimal
from django.utils import timezone
from ..access.permissions import visible_tasks, require_task_writer
from ..shared.errors import require
from ..shared.services import check_version, touch, find, number
from ..shared.serializers import record
from ..audit.services import log
from ..tasks.models import TaskProduct
from ..workshops.models import WorkshopResource, WorkshopTask, ProductionAllocation
from ..workshops.task_services import next_sequence
from .models import AssemblySheet, AssemblySheetLine, AssemblyTarget
from .requirements import target_requirement


def require_editor(ctx, task):
    from ..tasks.execution_modes import require_product_flow
    require_product_flow(task)
    from ..tasks.models import ProcurementTask
    ProcurementTask.objects.select_for_update().get(pk=task.pk)
    from ..tasks.mutation_guards import require_mutable
    require_mutable(task=task)
    ctx.require_business()
    require(visible_tasks(ctx).filter(pk=task.pk).exists(), "订单不存在或无权访问", status=404)
    require(task.received_at and task.status in ("received", "running", "partially_received"), "仅执行中的订单允许编制或下发装配任务单")
    require_task_writer(ctx, task)


def totals(target):
    if hasattr(target, '_read_assembly_totals'):
        return dict(target._read_assembly_totals)
    from ..workshops.receipt_progress import completed_quantity
    lines = target.sheet_lines.filter(sheet__status="issued")
    from ..task_handoff.models import ProductionSheetClaim
    claims = ProductionSheetClaim.objects.filter(active=True, sheet_line_id__in=target.sheet_lines.values("pk"))
    claimed = sum((row.quantity for row in claims), Decimal(0))
    allocated = sum((x.quantity for x in lines.exclude(pk__in=claims.values("sheet_line_id"))), Decimal(0)) + claimed
    assembled = target.completed_before_first_issue + sum((completed_quantity(t) for line in target.sheet_lines.all() for t in line.workshop_tasks.prefetch_related('warehouse_requests') if t.status != 'cancelled'), Decimal(0))
    return totals_from_facts(target, allocated, assembled)


def totals_from_facts(target, allocated, assembled):
    """The same quota calculation for fresh commands and batched read facts."""
    assembled = max(assembled, target.manual_completed_quantity)
    required = target_requirement(target.task_product, target,
        committed_quantity=max(target.completed_before_first_issue + allocated, assembled))['requiredQuantity']
    available = max(Decimal(0), required - max(target.completed_before_first_issue + allocated, assembled))
    return {"requiredQuantity": str(required), "allocated": str(allocated), "assembled": str(assembled), "available": str(available)}


def target_for(ctx, task, row):
    product = find(TaskProduct, row["taskProductId"], ledger_id=task.ledger_id)
    require(product.task_id == task.pk, "请选择本订单需要装配的自制产品")
    from ..production_bridge.demand_ownership import require_local_target
    require_local_target(product, row["splitKey"])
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
        from ..task_handoff.services import require_editable
        require_editable("assembly", sheet)
        require(sheet.status == "draft", "已下发装配单不能编辑", status=409)
    else:
        check_version(task, data["expectedVersion"])
    group = None  # Actual assembly team belongs to production scheduling.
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
    from ..task_handoff.services import projection
    lines = sheet.lines.select_related('target__task_product')
    return {**record(sheet), **projection('assembly',sheet), 'groupName':sheet.group.name if sheet.group_id else '生产端安排',
        'lines':[{**record(line)} for line in lines]}
