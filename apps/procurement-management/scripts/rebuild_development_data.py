#!/usr/bin/env python3
"""Rebuild only local procurement/warehouse development data from Product Archive."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from rebuild_support import runtime as rt
from rebuild_support.checkpoints import reset_plan

DATASET = "procurement-warehouse-development-v2"
PROC, WH = rt.APPS
COMMAND = "rebuild_procurement_development"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=["preview", "rebuild", "resume", "verify", "cleanup"],
        default="preview",
        nargs="?",
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--run-dir", type=Path)
    options = parser.parse_args()
    rt.local()
    if options.stage in ("rebuild", "resume") and not options.apply:
        parser.error("rebuild/resume 必须指定 --apply")
    if options.stage in ("resume", "verify", "cleanup") and not options.run_dir:
        parser.error("该阶段需要 --run-dir 指定原报告目录")
    directory = (
        options.run_dir
        or rt.ROOT
        / ".local/procurement-warehouse-rebuild"
        / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    ).resolve()
    path = directory / "report.json"
    report = (
        json.loads(path.read_text())
        if path.exists()
        else {"dataset": DATASET, "steps": {}, "owned": {PROC: {}, WH: {}}}
    )
    if report.get("dataset") != DATASET:
        raise RuntimeError("报告的数据集无效")
    if report.get("cleaned") and options.stage != "cleanup":
        raise RuntimeError("该数据集已清理，请另建重建运行")

    def save():
        rt.save(path, report)

    def step(name, app, stage, payload=None, apply=False):
        if name in report["steps"]:
            return report["steps"][name]
        print(name, flush=True)
        if report.get("pending") != name:
            report.pop("pendingBefore", None)
        report["pending"] = name
        before = rt.manage(app, [COMMAND, "records"]) if apply else {}
        report.setdefault("pendingBefore", before)
        save()
        result = rt.manage(
            app, [COMMAND, stage, *(["--apply"] if apply else [])], payload
        )
        if apply and stage != "reset":
            after = rt.manage(app, [COMMAND, "records"])
            owned = report["owned"][app]
            # A pending stage may have committed before the coordinator was interrupted.
            baseline = report.get("pendingBefore", before)
            for table, ids in after.items():
                fresh = set(ids) - set(baseline.get(table, []))
                owned[table] = sorted(set(owned.get(table, [])) | fresh)
        report["steps"][name] = result
        report.pop("pending", None)
        report.pop("pendingBefore", None)
        save()
        return result

    def export():
        result = rt.manage(PROC, [COMMAND, "export"])
        rt.save(directory / "manifest-v2.json", result)
        return result

    def sync(name):
        if name in report["steps"]:
            return
        print(name, flush=True)
        before = rt.manage(PROC, [COMMAND, "records"])
        report["pending"] = name
        report.setdefault("pendingBefore", before)
        save()
        result = rt.manage(
            PROC, ["sync_warehouse", "--ledger-id", meta["ledgerId"]], parsed=False
        )
        after = rt.manage(PROC, [COMMAND, "records"])
        for table, ids in after.items():
            report["owned"][PROC][table] = sorted(
                set(report["owned"][PROC].get(table, []))
                | (set(ids) - set(report["pendingBefore"].get(table, [])))
            )
        report.pop("pendingBefore", None)
        report.pop("pending", None)
        if json.loads(result["output"]).get("status") != "succeeded":
            raise RuntimeError("仓储同步未全部成功：" + result["output"])
        report["steps"][name] = result
        save()

    def verify():
        for app, baseline in report.get("preserved", {}).items():
            current = rt.manage(app, [COMMAND, "retained"])
            changed = [
                table + ":" + pk
                for table, rows in baseline.items()
                for pk, value in rows.items()
                if current.get(table, {}).get(pk) != value
            ]
            if changed:
                raise RuntimeError("保留配置发生变化：" + ",".join(changed[:10]))
        manifest = export()
        return {
            "procurement": rt.manage(PROC, [COMMAND, "verify"]),
            "warehouse": rt.manage(WH, [COMMAND, "verify"], manifest),
        }

    try:
        if options.stage == "cleanup":
            if not options.apply:
                print(
                    json.dumps(
                        {
                            "dataset": DATASET,
                            "ownedCounts": {
                                a: {t: len(v) for t, v in tables.items() if v}
                                for a, tables in report["owned"].items()
                            },
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            if report.get("cleaned"):
                return 0
            states = rt.pause()
            report.setdefault("cleanupWorkers", states)
            if "cleanupBackup" not in report:
                report["cleanupBackup"] = rt.backup(directory / "cleanup-backup")
            save()
            for app in (WH, PROC):
                if app in report.setdefault("cleanupSteps", []):
                    continue
                rt.manage(
                    app,
                    [COMMAND, "cleanup", "--apply"],
                    {
                        "dataset": DATASET,
                        "owned": {k: v for k, v in report["owned"][app].items() if v},
                    },
                )
                report["cleanupSteps"].append(app)
                save()
            report["cleaned"] = True
            save()
            rt.restore(report["cleanupWorkers"])
            return 0
        if options.stage == "verify":
            result = verify()
            report["verification"] = result
            report.pop("error", None)
            save()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        meta = step("preflight", PROC, "preflight")
        step("warehouse-preflight", WH, "preflight", meta)
        if options.stage == "preview":
            for app in rt.APPS:
                step(app + "-preview", app, "preview")
            print("仅预览；未修改业务数据。报告：" + str(path))
            return 0
        if options.stage == "rebuild" and report.get("completed"):
            raise RuntimeError("此运行已完成；使用 verify 或另建重建运行")
        if "workers" not in report:
            report["workers"] = rt.running_workers()
            save()
        rt.pause()
        if "backup" not in report:
            report["backup"] = rt.backup(directory / "backup")
            save()
        for app in (WH, PROC):
            if app + "-reset" not in report["steps"]:
                preview = rt.manage(app, [COMMAND, "preview"])
                plan, recovered = reset_plan(report, app, preview)
                report.setdefault("preserved", {})[app] = plan["preserved"]
                if recovered:
                    report["steps"][app + "-reset"] = plan
                    report.pop("pending", None)
                    report.pop("pendingBefore", None)
                    save()
                    continue
                save()
                step(
                    app + "-reset",
                    app,
                    "reset",
                    {"dataset": DATASET, "planHash": plan["planHash"]},
                    apply=True,
                )
        if report.get("resetPlans", {}).get(PROC, {}).get("attachmentKeys"):
            step(
                "reset-files",
                PROC,
                "remove-files",
                {
                    "dataset": DATASET,
                    "keys": report["resetPlans"][PROC]["attachmentKeys"],
                },
                apply=True,
            )
        if "material-sync" not in report["steps"]:
            print("material-sync", flush=True)
            result = rt.manage(
                PROC, ["sync_product_archive_materials", "--full"], parsed=False
            )
            if json.loads(result["output"]).get("status") != "complete":
                raise RuntimeError("全量物料同步未完成：" + result["output"])
            after = rt.manage(PROC, [COMMAND, "records"])
            report["steps"]["material-sync"] = result
            # Product Archive cache is retained on dataset cleanup; only generated cases are owned.
            report["materialBaseline"] = after
            save()
        meta = step("catalog", PROC, "catalog", {"dataset": DATASET}, apply=True)
        step("warehouse-catalog", WH, "catalog", meta, apply=True)
        step("cases", PROC, "cases", {"dataset": DATASET}, apply=True)
        step("warehouse-purchases", WH, "purchases", export(), apply=True)
        step("purchase-feedback", WH, "deliver", export(), apply=True)
        sync("purchase-pull")
        step("production", PROC, "production", {"dataset": DATASET}, apply=True)
        step("warehouse-production", WH, "production", export(), apply=True)
        sync("production-pull")
        step("assembly", PROC, "assembly", {"dataset": DATASET}, apply=True)
        step("warehouse-finished", WH, "finished", export(), apply=True)
        sync("finished-pull")
        step("warehouse-shipping", WH, "shipping", export(), apply=True)
        sync("shipping-pull")
        step("finance", PROC, "finance", {"dataset": DATASET}, apply=True)
        sync("final-pull-1")
        sync("final-pull-2")
        report["verification"] = verify()
        report["completed"] = True
        report.pop("error", None)
        save()
        rt.restore(report["workers"])
        print("重建及验收完成。报告：" + str(path))
    except BaseException as exc:
        report["error"] = str(exc)
        save()
        if options.stage in ("rebuild", "resume", "cleanup"):
            rt.pause()
        print(str(exc))
        print("报告：" + str(path))
        retry = "resume" if options.stage in ("rebuild", "resume") else options.stage
        apply_flag = " --apply" if retry in ("resume", "cleanup") else ""
        print(
            "续跑：python3 apps/procurement-management/scripts/rebuild_development_data.py "
            + retry
            + apply_flag
            + " --run-dir "
            + str(directory)
        )
        return 1
    return 0


if __name__ == "__main__":
    with rt.operation_lock():
        raise SystemExit(main())
