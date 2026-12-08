from django.core.management.base import CommandError
from django.db import transaction

from ...bom.services import calculate
from ...catalogs.models import Ledger
from ..commerce import development_document
from ...purchases.models import PurchaseOrder
from ...settlement.models import InputInvoice, PaymentRequest, PaymentTransaction, PurchaseExpense
from ...tasks.archive_checks import evaluate
from ...tasks.flow_progress import task_completion
from ...tasks.models import TaskArchive
from ...tasks.services import archive_task
from ...workshops.models import WorkshopTask, ProductionReport
from .common import DATASET, CASE_LABELS, identity, require_development
from .lifecycle import manifest


def describe():
    ledger = Ledger.objects.get(pk=identity("ledger"))
    cases = {}
    for case, label in CASE_LABELS.items():
        doc = development_document(identity("sales:" + case))
        task = doc.task_links.get().task
        cases[case] = {"label": label, "taskId": str(task.pk), "taskNumber": task.number,
                       "demandNumber": doc.number, "status": task.status,
                       "url": f"/procurement-management/?ledgerId={ledger.pk}&view=workflow&task={task.pk}"}
    models = {"purchases": PurchaseOrder, "workshopTasks": WorkshopTask, "reports": ProductionReport,
              "expenses": PurchaseExpense, "invoices": InputInvoice, "requests": PaymentRequest,
              "payments": PaymentTransaction}
    return {"dataset": DATASET, "ledgerId": str(ledger.pk), "ledgerCode": ledger.code,
            "ledgerName": ledger.name, "cases": cases,
            "counts": {key: model.objects.filter(ledger=ledger).count() for key, model in models.items()}}


def validate_created(ctxs):
    task = development_document(identity("sales:closeout")).task_links.get().task
    checks = evaluate(task)
    if not all(row["done"] for row in checks):
        raise CommandError("闭环数据未通过归档检查：" + "；".join(row["label"] for row in checks if not row["done"]))
    ratios = task_completion(task, checks=checks)
    unfinished = [key for key, value in ratios.items() if key != "archive" and value < 1]
    if unfinished:
        raise CommandError("闭环节点未完成：" + "、".join(unfinished))
    if not TaskArchive.objects.filter(task=task, status="completed").exists():
        # Prove the archive command succeeds, leaving the sample actionable in UI.
        with transaction.atomic():
            task.refresh_from_db()
            archive_task(ctxs["manager"], task.pk, {"expectedVersion": task.row_version,
                "status": "completed", "conclusion": "开发联调归档验证（回滚）", "checklist": [], "attachmentIds": []})
            transaction.set_rollback(True)
    return {"archiveChecks": checks, "nodePercentages": {key: int(value * 100) for key, value in ratios.items()},
            "archiveCommand": "passed"}


def verify(source):
    require_development()
    state = manifest()
    if not state:
        raise CommandError("闭环联调数据尚未导入")
    if state.payload["productCode"] != source["product"]["kingdeeCode"]:
        raise CommandError("指定产品与已导入数据不一致")
    # No new roles or records on verify; role grants are checked against Auth.
    from ...access.queries import AccessContext, roles_for
    ctxs = {}
    for role, user in state.payload["people"].items():
        ctx = AccessContext(user, user, False, False, roles_for(user, source["departments"], source["employees"]),
            source["departments"], source["employees"], source["orgRevision"])
        ctx.employee(user, business=True)
        ctxs[role] = ctx
    doc = development_document(identity("sales:bom"))
    task = doc.task_links.get().task
    preview = calculate(ctxs["purchaser"], {"taskProductId": task.products.get().pk,
        "expectedVersion": task.row_version}, preview=True)
    if not preview["canConfirm"]:
        raise CommandError("待拆料案例存在阻断：" + "；".join(row["message"] for row in preview["blockingIssues"]))
    return {**describe(), **validate_created(ctxs), "bomCanConfirm": True,
            "bomRevision": preview["source"]["revision"], "bomLines": len(preview["lines"]),
            "warehouseFacts": "开发模拟快照，非仓储真实过账", "people": state.payload["people"]}
