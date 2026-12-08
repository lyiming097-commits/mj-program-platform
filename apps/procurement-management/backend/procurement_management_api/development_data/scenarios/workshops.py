from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from ...assembly import services as assembly
from ...assembly.models import AssemblySheet
from ...assembly.serializers import Save
from ...bom import services as bom
from ...bom.serializers import ConfirmInput
from ...production.models import ProductionOrder
from ...workshops import execution
from ...workshops.models import WorkshopTask
from ..process_execution import issue, dispatch
from ..rebuild.common import validated
from .common import NOTE, identity


def source(suite, key, title, *, category="workshops"):
    task = suite.task(key, title, category=category, operations=["查看生产来源", "查看执行进度"])
    task.refresh_from_db()
    run = bom.calculate(suite.ctxs["purchaser"], {
        "taskProductId": task.products.get().pk, "expectedVersion": task.row_version})
    parent_ids = set(run.lines.values_list("parent_line_id", flat=True))
    line = next(row for row in run.lines.filter(source_type="make").order_by("line_no")
        if row.pk not in parent_ids and row.quantity == row.quantity.to_integral_value())
    bom.confirm(suite.ctxs["purchaser"], run.pk, validated(ConfirmInput, {
        "expectedVersion": run.row_version, "note": NOTE,
        "items": [{"runLineId": str(line.pk), "action": "production", "quantity": str(line.quantity), "note": NOTE}],
    }))
    order = ProductionOrder.objects.get(task=task)
    return task, order


def report(suite, task, *, partial=False):
    for index in range(1 if partial else len(task.operations)):
        execution.report(suite.ctxs["production"], task, {
            "expectedVersion": task.row_version, "operationIndex": index,
            "quantity": max(Decimal(1), task.quantity // 2) if partial else task.quantity,
            "workerUserId": suite.ctxs["production"].user_id, "wageMode": "",
            "hours": Decimal(0), "rate": Decimal(0), "note": NOTE})
        task.refresh_from_db()


def handoff(suite, task, *, rework=False):
    execution.handoff(suite.ctxs["production"], task, {
        "expectedVersion": task.row_version, "decision": "rework" if rework else "accept",
        "recipientUserId": suite.ctxs["purchaser"].user_id,
        "reworkFrom": len(task.operations) - 1 if rework else 0, "note": NOTE + "；末道外观复检",
    })
    task.refresh_from_db()


def prepare(suite):
    _, draft = source(suite, "production-draft", "28 自制生产草稿待下达")
    suite.record("production-draft:order", "28 生产草稿", "workshops", draft, ["选择车间", "下达生产"])
    stages = {"pending": "待生产", "running": "分批报工中",
        "done": "生产完毕待交接", "handed": "已交接待入库"}
    for code, name in [("sheet", "钣金"), ("wood", "木工")]:
        for stage, label in stages.items():
            key, title = f"{code}-{stage}", name + label
            _, order = source(suite, key, title)
            ids = issue(suite.ctxs["purchaser"], order, {"expectedVersion": order.row_version, "workshops": [code]})["taskIds"]
            task = WorkshopTask.objects.get(pk=ids[0])
            if stage in {"running", "done", "handed"}:
                report(suite, task, partial=stage == "running")
            if stage == "handed":
                handoff(suite, task)
            suite.record(key + ":workshop", title, "workshops", task,
                ["查看生产内容", "分批报工", "交接与查看历史"], taskId=str(task.procurement_task_id))
    _, order = source(suite, "sheet-rework", "钣金末道返工")
    ids = issue(suite.ctxs["purchaser"], order, {"expectedVersion": order.row_version, "workshops": ["sheet", "wood"]})["taskIds"]
    task = WorkshopTask.objects.get(pk=ids[0])

    report(suite, task)
    handoff(suite, task, rework=True)
    suite.record("sheet-rework:workshop", "钣金返工与跨车间前置约束", "workshops", task,
        ["末道返工报工", "重新交接", "后道木工办理"], taskId=str(task.procurement_task_id))
    for stage, title in [("draft", "装配任务单草稿"), ("issued", "装配已下达待齐料")]:
        # A real confirmed make disposition gives kitting a traceable BOM.
        # Remaining leaves deliberately await disposition/receipt, so this is
        # a shortage scenario rather than an unknown/missing-BOM scenario.
        task, _ = source(suite, "assembly-" + stage, title, category="assembly")
        task.refresh_from_db()
        result = assembly.save(suite.ctxs["purchaser"], task, validated(Save, {
            "operationId": str(identity("assembly:" + stage)), "expectedVersion": task.row_version,
            "taskId": str(task.pk), "documentDate": suite.today.isoformat(), "taskType": "standard",
            "purposes": ["开发调试"], "contractName": NOTE, "orderNumber": task.number,
            "groupId": str(suite.resources[("assembly", 1)].pk),
            "leaderUserId": suite.ctxs["production"].user_id, "compilerUserId": suite.ctxs["purchaser"].user_id,
            "lines": [{"taskProductId": str(task.products.get().pk), "quantity": "10", "dueDate": suite.due.isoformat()}],
        }))
        sheet = AssemblySheet.objects.get(pk=result["id"])
        if stage != "draft":
            dispatch(suite.ctxs["purchaser"], sheet)
            sheet.refresh_from_db()
            workshop = WorkshopTask.objects.get(assembly_line__sheet=sheet)

        suite.record("assembly-" + stage + ":sheet", title, "assembly", sheet,
            ["编辑草稿", "下发装配", "打印任务单", "核对齐料"], taskId=str(task.pk))
