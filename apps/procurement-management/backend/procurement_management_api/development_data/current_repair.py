"""Preview/apply old sample repairs and distinguish intake readiness from real BOMs."""
from django.core.management.base import CommandError
from django.db import transaction

from ..access.queries import AccessContext, roles_for
from ..material_sync.queries import resolve_materials
from ..material_sync.writer import apply_materials
from ..prototype_seed.common import identity
from ..tasks.intake import intake_series
from ..tasks.models import ProcurementTask
from .current_sources import read_current_sources
from .repair import prepare


def repair_current(*, apply=False, users=None):
    source = read_current_sources(users)
    with transaction.atomic():
        result = prepare(source["data"], apply=True)
        result["materialSync"] = apply_materials(source["materials"])
        tasks = ProcurementTask.objects.filter(pk__in=[identity("procurementtask", spec["number"])
                                                       for spec in source["data"]["tasks"]])
        user = source["users"]["purchaser"]
        ctx = AccessContext(user, user, False, False,
            roles_for(user, source["departments"], source["employees"]),
            source["departments"], source["employees"], source["revision"])
        issues = [f"{task.number}：{issue}" for task in tasks
                  for group in intake_series(ctx, task) for issue in group["issues"]]
        missing = sum(task.products.filter(item=None).count() for task in tasks)
        disabled = sum(task.products.filter(item__enabled=False).count() for task in tasks)
        _, material_issues, _ = resolve_materials(source["bomRows"])
        if missing or disabled or issues or material_issues:
            raise CommandError("修复仍有阻断，整批回滚：" + "；".join(
                issues + [row["message"] for row in material_issues] + ([f"未绑定物料 {missing} 条"] if missing else [])
                + ([f"物料已停用 {disabled} 条"] if disabled else [])))
        unmatched, without_bom, unit_differences = [], [], []
        for spec in source["data"]["products"]:
            entry = source["entries"].get(spec["code"])
            row = {"code": spec["code"], "name": spec["name"], "unit": spec["unit"], "supply": spec["supply"]}
            if not entry:
                unmatched.append(row)
            elif not entry.get("bom"):
                without_bom.append(row)
            if entry and entry["product"].get("unit") != spec["unit"]:
                unit_differences.append({**row, "archiveUnit": entry["product"].get("unit"),
                                         "resolution": "保留销售明细单位；未自动换算"})
        result.update(applied=apply, intakeTasks=tasks.count(), intakeIssues=[],
            linkedProducts=sum(task.products.count() for task in tasks),
            realBomProducts=sum(bool(row.get("bom")) for row in source["entries"].values()),
            realBomRows=len(source["bomRows"]), unmatchedProducts=unmatched,
            productsWithoutBom=without_bom, unitDifferences=unit_differences)
        if not apply:
            transaction.set_rollback(True)
    return result
