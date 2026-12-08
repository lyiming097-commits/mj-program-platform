from decimal import Decimal
from django.utils import timezone
from ..shared.errors import require
from ..shared.services import check_version, touch, line_total
from ..shared.serializers import record
from ..audit.services import log
from .models import ProductionReport, ProductionHandoff
from .task_services import require_execution, invalidate, project_production


def report(ctx, task, data):
    require_execution(ctx, task)
    from .receipt_progress import require_workshop_execution
    require_workshop_execution(task)
    check_version(task, data["expectedVersion"])
    require(task.status not in ("done", "handed_off"), "当前任务已完成，不能重复报工")
    index = data["operationIndex"]
    require(task.rework_start <= index < len(task.operations), "工序不存在或不在本轮返工范围")
    totals = [Decimal(x) for x in task.operation_totals]
    limit = task.quantity if index == 0 else totals[index - 1]
    if index == 0 and task.predecessor_id:
        limit = min(limit, task.predecessor.handed_quantity)
    if task.assembly_line_id and not task.plan_details.get("integrationBatchId"):
        from ..assembly.kitting import ready_quantity
        ready, reasons = ready_quantity(task.assembly_line.target)
        siblings = task.assembly_line.target.sheet_lines.filter(sheet__status="issued").exclude(pk=task.assembly_line_id)
        from .receipt_progress import completed_quantity
        used = sum((completed_quantity(x) for line in siblings for x in line.workshop_tasks.prefetch_related('warehouse_requests') if x.status != 'cancelled'), Decimal(0))
        require(ready - used > totals[index], "齐料不足：" + "；".join(reasons or ["可装配额度已用完"]), code="KIT_NOT_READY", status=409)
        limit = min(limit, ready - used)
    from .material_readiness import report_limit, require_report_quantity
    limit, material = report_limit(task, limit)
    qty = data.get("quantity")
    require_report_quantity(material, totals[index], qty)
    qty = limit - totals[index] if qty is None else qty
    require(qty > 0 and (task.scheduling_mode == 'operation' or qty == qty.to_integral_value()), "报工数量须大于零；历史任务仍使用整数数量")
    require(totals[index] + qty <= limit, "报工超过前道可交付量或剩余额度", code="REPORT_QUANTITY_EXCEEDED", status=409)
    worker = ctx.employee(data["workerUserId"])
    mode = data["wageMode"]
    if task.workshop.code == "assembly":
        require(mode in ("time", "piece"), "装配登记请选择计时或计件")
        require(mode != "time" or data["hours"] > 0, "计时登记须填写正数工时")
    else:
        require(not mode and data["rate"] == 0 and data["hours"] == 0, "仅装配登记支持计时计件依据")
    wage = line_total(data["hours"] if mode == "time" else qty, data["rate"]) if mode else Decimal(0)
    row = ProductionReport.objects.create(ledger_id=task.ledger_id, task=task, cycle=task.cycle, operation_index=index, operation_name=task.operations[index], quantity=qty, worker_user_id=data["workerUserId"], worker_name=worker.get("name", data["workerUserId"]), wage_mode=mode, hours=data["hours"], rate=data["rate"], wage_amount=wage, note=data["note"], occurred_at=data.get("occurredAt", timezone.now()), created_by_user_id=ctx.user_id)
    totals[index] += qty
    task.operation_totals = [str(x) for x in totals]
    task.completed_quantity = totals[-1]
    ratio = task.completed_quantity * 100 / task.quantity
    task.status = "done" if task.workshop.min_percent <= ratio < task.workshop.max_percent else "running"
    touch(task, ctx)
    project_production(ctx, task)
    invalidate(ctx, task)
    from ..production_bridge.execution import emit
    emit(task, ctx)
    log(ctx, task, "report", {"reportId": str(row.pk)})
    return {"task": record(task), "report": record(row)}


def handoff(ctx, task, data):
    require_execution(ctx, task)
    from .receipt_progress import require_workshop_execution
    require_workshop_execution(task)
    check_version(task, data["expectedVersion"])
    require(task.status == "done", "仅已完工任务可以人工交接")
    person = ctx.employee(data["recipientUserId"])
    decision = data["decision"]
    if decision == "rework":
        require(task.workshop.code == "sheet", "仅钣金车间支持此返工流程")
        require(data["note"], "请填写不合格原因")
        require(data["reworkFrom"] < len(task.operations), "返工工序不存在")
        require(not task.production_line or task.production_line.qualified_quantity == 0, "已有合格入库，不能直接返工", status=409)
        require(not task.successors.filter(reports__isnull=False).exists(), "后车间已执行，不能回退前车间", status=409)
    row = ProductionHandoff.objects.create(ledger_id=task.ledger_id, task=task, cycle=task.cycle, decision=decision, quantity=task.completed_quantity, recipient_user_id=data["recipientUserId"], recipient_name=person.get("name", data["recipientUserId"]), rework_from=data["reworkFrom"], note=data["note"], occurred_at=data.get("occurredAt", timezone.now()), created_by_user_id=ctx.user_id)
    if decision == "rework":
        task.cycle += 1
        task.rework_start = data["reworkFrom"]
        task.operation_totals = [x if i < task.rework_start else "0" for i, x in enumerate(task.operation_totals)]
        task.completed_quantity, task.status = Decimal(0), "running"
    else:
        task.handed_quantity, task.status = task.completed_quantity, "handed_off"
    touch(task, ctx)
    project_production(ctx, task)
    invalidate(ctx, task)
    from ..production_bridge.execution import emit
    emit(task, ctx)
    log(ctx, task, "handoff", {"handoffId": str(row.pk), "decision": decision})
    return {"task": record(task), "handoff": record(row)}
