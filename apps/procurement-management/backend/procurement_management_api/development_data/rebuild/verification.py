"""Read-only dataset checks against real warehouse fact projections."""

from django.core.management.base import CommandError
from django.db import transaction
from ...tasks.services import archive_task
from ...tasks.models import TaskArchive
from ...tasks.archive_checks import evaluate
from ...tasks.flow_progress import task_completion
from ...warehouse.models import WarehouseFeedback
from ...warehouse_sync.models import WarehouseSyncRun
from ...bom.services import calculate
from .catalog import contexts, source, fingerprints
from .common import state
from .cases import task
from .exports import export
from .quantities import verify as verify_quantities


def verify_sync_runs(ledger):
    # A scheduled poll may be running while this read-only check executes.
    runs = list(
        WarehouseSyncRun.objects.filter(
            ledger=ledger, finished_at__isnull=False
        ).order_by("-created_at")[:2]
    )
    if len(runs) != 2 or any(
        r.status != "succeeded" or r.failure_count or r.unbound_records for r in runs
    ):
        raise CommandError("最近两轮仓储同步尚未全部成功")
    return runs


def verify():
    src = source()
    ctxs = contexts(src)
    if fingerprints(src) != state("catalog").payload["sourceFingerprints"]:
        raise CommandError("产品档案、Auth 或公司主体来源发生变化")
    obj = task("closeout")
    checks = evaluate(obj)
    percentages = task_completion(obj, checks=checks)
    incomplete = [k for k, v in percentages.items() if k != "archive" and v < 1]
    if incomplete or not all(row["done"] for row in checks):
        raise CommandError(
            "待归档案例未完成：" + str({"nodes": incomplete, "checks": checks})
        )
    if not TaskArchive.objects.filter(task=obj, status="completed").exists():
        with transaction.atomic():
            obj.refresh_from_db()
            archive_task(
                ctxs["manager"],
                obj.pk,
                {
                    "expectedVersion": obj.row_version,
                    "status": "completed",
                    "conclusion": "联调归档验证（回滚）",
                    "checklist": [],
                    "attachmentIds": [],
                },
            )
            transaction.set_rollback(True)
    bomtask = task("bom")
    result = calculate(
        ctxs["purchaser"],
        {
            "taskProductId": bomtask.products.get().pk,
            "expectedVersion": bomtask.row_version,
        },
        preview=True,
    )
    if not result["canConfirm"]:
        raise CommandError("待拆料案例被阻断：" + str(result["blockingIssues"]))
    runs = verify_sync_runs(src["ledger"])
    if (
        WarehouseFeedback.objects.filter(ledger=src["ledger"])
        .exclude(source_app="warehouse-management")
        .exists()
    ):
        raise CommandError("联调数据混入非仓储真实回执")
    manifest = export()
    quantities = verify_quantities(manifest)
    return {
        **manifest,
        "quantities": quantities,
        "archiveChecks": checks,
        "nodePercentages": {k: int(v * 100) for k, v in percentages.items()},
        "archiveCommand": "passed",
        "sourceFingerprints": fingerprints(src),
        "bomCanConfirm": True,
        "bomLines": len(result["lines"]),
        "syncRuns": [str(r.pk) for r in runs],
    }
