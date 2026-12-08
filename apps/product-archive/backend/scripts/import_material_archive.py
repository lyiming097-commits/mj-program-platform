"""Offline, insert-only import of the approved 20261117 material workbook.

Run with the current product-archive backend's Python/settings. Preview is
read-only; applying requires the exact preview digest. No HTTP import route.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import uuid

SOURCE_SHA256 = "482b8ca71d25c3ccf89bedce9ef3af34251b60eda9d07073265e9d61904a397c"
DEFER_SHA256 = "533527151f3b83cf10e93aac2d18fafb522ac2f51fa1ef6399e56af277ea8d22"
ACTOR_ID = "system-material-file-import"
ACTOR_NAME = "物料档案文件导入"
DEFER_SHEETS = frozenset({"控制字符1条", "疑似字符丢失38条", "规格零值1条", "规格疑似错填15组", "型号参数矛盾2条"})
FIELD_MAP = {
    "物料代码": ("materialCode", "material_code"),
    "物料名称": ("materialName", "material_name"),
    "物料规格": ("materialSpec", "material_spec"),
    "物料全称": ("materialFullName", "material_full_name"),
    "来源类型": ("supplyType", "supply_type"),
    "一级科目": ("subjectLevelOne", "subject_level_one"),
    "二级科目": ("subjectLevelTwo", "subject_level_two"),
    "三级科目": ("subjectLevelThree", "subject_level_three"),
    "物料分类": ("materialCategory", "material_category"),
    "单位": ("unit", "unit"),
}


class ImportBlocked(ValueError):
    pass


def canonical(value):
    from django.core.serializers.json import DjangoJSONEncoder
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), cls=DjangoJSONEncoder)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def normalize_row(row):
    from product_archive.views import normalize_base_bom_material_payload
    payload = {}
    for label, (key, _) in FIELD_MAP.items():
        value = row.get(label)
        if not isinstance(value, str):
            raise ImportBlocked(f"{label}必须为文本：{row.get('物料代码')}")
        payload[key] = value
    if row.get("启用状态") != "启用" or payload["unit"] or payload["materialCategory"]:
        raise ImportBlocked("新增行必须启用，单位及物料分类必须留空")
    if not all(payload[key] for key in ("materialFullName", "subjectLevelOne", "subjectLevelTwo", "subjectLevelThree", "supplyType")):
        raise ImportBlocked("全称、来源及三级科目不可缺失")
    try:
        fields = normalize_base_bom_material_payload(payload)
    except ValueError as exc:
        raise ImportBlocked(str(exc)) from exc
    for label, (_, field) in FIELD_MAP.items():
        if fields[field] != row[label]:
            raise ImportBlocked(f"字段校验会改写原文，需核对：{row['物料代码']} / {label}")
    return {"code": fields["material_code"], "sourceRow": row["原表行号"], "fields": fields}


def load_workbook(path):
    import xlrd
    content = Path(path).read_bytes()
    if hashlib.sha256(content).hexdigest() != SOURCE_SHA256:
        raise ImportBlocked("输入文件SHA-256不符")
    book = xlrd.open_workbook(file_contents=content)

    def records(name):
        sheet = book.sheet_by_name(name)
        headers = sheet.row_values(0)
        if len(set(headers)) != len(headers):
            raise ImportBlocked("重复表头")
        for i in range(1, sheet.nrows):
            if sheet.cell_type(i, 0) != xlrd.XL_CELL_TEXT:
                raise ImportBlocked("物料代码必须是文本")
            yield dict(zip(headers, sheet.row_values(i)))

    raw_new = list(records("新增候选28658条"))
    keep = list(records("同码保留3105条"))
    new_codes = [r["物料代码"] for r in raw_new]
    keep_codes = [r["物料代码"] for r in keep]
    combined = new_codes + keep_codes
    if len(raw_new) != 28658 or len(keep) != 3105 or len({c.upper() for c in combined}) != 31763:
        raise ImportBlocked("行数、重复编码或分组不符")
    quality = book.sheet_by_name("质量核查线索")
    quality_headers = quality.row_values(0)
    deferred_reasons = {}
    for i in range(1, quality.nrows):
        row = dict(zip(quality_headers, quality.row_values(i)))
        if row["原盘点工作表"] in DEFER_SHEETS and row["代码"] in new_codes:
            deferred_reasons.setdefault(row["代码"], []).append(row["原盘点工作表"])
    if len(deferred_reasons) != 64 or digest(sorted(deferred_reasons)) != DEFER_SHA256:
        raise ImportBlocked("64条固定暂缓清单不符")
    candidates = [normalize_row(r) for r in raw_new if r["物料代码"] not in deferred_reasons]
    deferred = [{"code": r["物料代码"], "sourceRow": r["原表行号"], "reasons": sorted(set(deferred_reasons[r["物料代码"]]))} for r in raw_new if r["物料代码"] in deferred_reasons]
    return {"sourceSha256": SOURCE_SHA256, "candidates": candidates, "keepCodes": keep_codes, "deferred": deferred}


def runtime_fingerprint():
    from product_archive import models, views
    return {"script": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "models": hashlib.sha256(Path(models.__file__).read_bytes()).hexdigest(),
            "views": hashlib.sha256(Path(views.__file__).read_bytes()).hexdigest()}


def material_snapshot():
    from product_archive.models import ProductArchiveBaseBomMaterial as Material
    return list(Material.objects.order_by("pk").values())


def business_snapshot():
    """Content hashes for unrelated app tables, within this transaction snapshot."""
    from django.db import connection
    tables = [table for table in connection.introspection.table_names()
              if table.startswith("product_archive_") and table not in {"product_archive_base_bom_material", "product_archive_history"}]
    proof = {}
    with connection.cursor() as cursor:
        for table in sorted(tables):
            cursor.execute(f"SELECT to_jsonb(t)::text FROM {connection.ops.quote_name(table)} t ORDER BY to_jsonb(t)::text")
            checksum = hashlib.sha256()
            count = 0
            for (value,) in cursor:
                checksum.update(value.encode())
                checksum.update(b"\n")
                count += 1
            proof[table] = {"count": count, "sha256": checksum.hexdigest()}
    return proof


def build_plan(dataset, snapshot):
    existing = {}
    for row in snapshot:
        code = row["material_code"].upper()
        if code in existing:
            raise ImportBlocked(f"正式库存在大小写等价编码：{code}")
        existing[code] = row
    absent_keep = sorted(set(dataset["keepCodes"]) - existing.keys())
    if absent_keep:
        raise ImportBlocked(f"原同码保留记录已缺失：{absent_keep[:5]}")
    deferred_present = [r["code"] for r in dataset["deferred"] if r["code"] in existing]
    if deferred_present:
        raise ImportBlocked(f"暂缓编码已在正式库出现：{deferred_present[:5]}")
    create, replayed, conflicts = [], [], []
    candidate_codes = [r["code"] for r in dataset["candidates"]]
    if len(candidate_codes) != len(set(candidate_codes)):
        raise ImportBlocked("新增候选重复编码")
    for row in dataset["candidates"]:
        old = existing.get(row["code"])
        if old is None:
            create.append(row)
        else:
            different = [key for key, value in row["fields"].items() if old.get(key) != value]
            if different or old["deleted_at"] is not None:
                conflicts.append({"code": row["code"], "fields": different, "deleted": old["deleted_at"] is not None})
            else:
                replayed.append({"code": row["code"], "id": old["id"]})
    policy = {"sourceSha256": dataset["sourceSha256"], "deferred": dataset["deferred"],
              "keepCodes": dataset["keepCodes"], "candidates": dataset["candidates"],
              "mode": "insert-only-preserve-existing-v1", "actor": [ACTOR_ID, ACTOR_NAME]}
    counts = {"before": len(snapshot), "create": len(create), "preserve": len(dataset["keepCodes"]),
              "deferred": len(dataset["deferred"]), "replayed": len(replayed), "conflicts": len(conflicts),
              "expectedAfter": len(snapshot) + len(create)}
    fingerprint = {"policySha256": digest(policy), "runtime": runtime_fingerprint(), "databaseSha256": digest(snapshot)}
    return {"counts": counts, "digest": digest(fingerprint), "fingerprint": fingerprint,
            "create": create, "replayed": replayed, "conflicts": conflicts}


def preview(dataset):
    from django.db import connection, transaction
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return build_plan(dataset, material_snapshot())


def apply_import(dataset, expected_digest):
    from django.db import connection, transaction
    from django.utils import timezone
    from product_archive.models import ProductArchiveBaseBomMaterial as Material, ProductArchiveHistory as History
    if not expected_digest:
        raise ImportBlocked("正式执行必须提供 --expected-digest")
    if connection.in_atomic_block:
        raise ImportBlocked("正式写入必须使用独立的最外层事务")
    batch_id = uuid.uuid4().hex
    with transaction.atomic(durable=True):
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '15s'")
            cursor.execute("SET LOCAL statement_timeout = '120s'")
            # SHARE ROW EXCLUSIVE excludes ordinary DML but permits readers.
            cursor.execute("LOCK TABLE product_archive_base_bom_material IN SHARE ROW EXCLUSIVE MODE")
        before = material_snapshot()
        plan = build_plan(dataset, before)
        if plan["digest"] != expected_digest:
            raise ImportBlocked("预检摘要已失效；未写入，需重新预检")
        if plan["conflicts"]:
            raise ImportBlocked(f"候选同码冲突：{plan['conflicts'][:5]}")
        unrelated_before = business_snapshot()
        objects = [Material(**row["fields"], created_by=ACTOR_ID, created_by_name=ACTOR_NAME,
                            updated_by=ACTOR_ID, updated_by_name=ACTOR_NAME) for row in plan["create"]]
        Material.objects.bulk_create(objects, batch_size=500)
        after = material_snapshot()
        old_ids = {r["id"] for r in before}
        if [r for r in after if r["id"] in old_ids] != before:
            raise ImportBlocked("原有物料发生变化，整批回滚")
        created = {r["material_code"]: r for r in after if r["id"] not in old_ids}
        if len(after) != plan["counts"]["expectedAfter"] or len(created) != len(objects):
            raise ImportBlocked("新增数量不符，整批回滚")
        for row in plan["create"]:
            actual = created.get(row["code"])
            if actual is None or any(actual[k] != v for k, v in row["fields"].items()):
                raise ImportBlocked(f"新增字段核对失败：{row['code']}")
            if actual["created_by"] != ACTOR_ID or actual["deleted_at"] is not None:
                raise ImportBlocked("新增审计来源或状态不符")
        unrelated_after = business_snapshot()
        if unrelated_after != unrelated_before:
            raise ImportBlocked("非物料业务表出现变化，整批回滚")
        manifest = [{"code": r["code"], "id": created[r["code"]]["id"], "sourceRow": r["sourceRow"]} for r in plan["create"]]
        now = timezone.now()
        result = {"status": "committed" if objects else "unchanged", "batchId": batch_id,
                  "counts": plan["counts"], "digest": plan["digest"], "fingerprint": plan["fingerprint"],
                  "created": manifest, "createdManifestSha256": digest(manifest), "beforeSha256": digest(before),
                  "afterSha256": digest(after), "businessTables": unrelated_after,
                  "completedAt": now.isoformat(), "actorId": ACTOR_ID, "actorName": ACTOR_NAME}
        if objects:
            History.objects.create(code=f"MATIMP-{batch_id}", target_type="materialImport", target_id=batch_id,
                action="物料档案文件导入", operator=ACTOR_NAME, time_text=timezone.localtime(now).strftime("%Y-%m-%d %H:%M:%S"),
                payload={k: v for k, v in result.items() if k not in {"created", "businessTables"}})
    return result


def write_reports(report_dir, dataset, plan, result=None):
    root = Path(report_dir)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    def save_json(name, data):
        with (root / name).open("x", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, default=str)
            handle.write("\n")
    save_json("result.json" if result else "preflight.json", result or {k: v for k, v in plan.items() if k != "create"})
    groups = {
        "deferred.csv": dataset["deferred"],
        "preserved.csv": [{"code": c, "action": "preserve-no-update"} for c in dataset["keepCodes"]],
        "conflicts.csv": plan["conflicts"],
        "replayed.csv": plan["replayed"],
        "created.csv" if result else "candidates.csv": result["created"] if result else [{k: v for k,v in r.items() if k != "fields"} for r in plan["create"]],
    }
    for name, rows in groups.items():
        with (root / name).open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else ["code"])
            writer.writeheader()
            writer.writerows(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-digest")
    args = parser.parse_args(argv)
    if args.report_dir.exists() and any(args.report_dir.iterdir()):
        parser.error("报告目录必须为空，避免覆盖既有执行记录")
    if args.apply and not args.expected_digest:
        parser.error("--apply 必须同时提供 --expected-digest")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
    import django
    django.setup()
    from django.db import connection
    if connection.vendor != "postgresql":
        parser.error("本维护脚本仅支持PostgreSQL")
    dataset = load_workbook(args.source)
    plan = preview(dataset)
    if args.apply:
        # Reports directory must be writable before opening the write transaction.
        args.report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        probe = args.report_dir / ".write-probe"
        with probe.open("x") as handle:
            handle.write("pre-commit-report-check")
        probe.unlink()
        result = apply_import(dataset, args.expected_digest)
        print(canonical({k: v for k,v in result.items() if k not in {"created", "businessTables"}}), flush=True)
        try:
            write_reports(args.report_dir, dataset, plan, result)
        except Exception:
            print("事务已提交，报告写入失败；先按batchId只读核查，禁止盲目重试。", file=sys.stderr)
            raise
    else:
        write_reports(args.report_dir, dataset, plan)
        print(canonical({k: v for k,v in plan.items() if k not in {"create", "replayed"}}), flush=True)
        if plan["conflicts"]:
            raise ImportBlocked("发现同码候选冲突，已输出报告")


if __name__ == "__main__":
    try:
        main()
    except ImportBlocked as exc:
        print(f"IMPORT_BLOCKED: {exc}", file=sys.stderr)
        raise SystemExit(2)
