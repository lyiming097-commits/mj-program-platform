#!/usr/bin/env python3
"""Read-only Excel/live-catalog reconciliation; this tool never writes settings or roles."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

import openpyxl


def text(value):
    return str(value).strip() if value is not None else ""


def observe(container, names):
    source = '''
import json
from django.db import connection, transaction
from procurement_management_api.access.queries import roles_for
from procurement_management_api.catalogs.models import ProductSeries
from procurement_management_api.org_client import get_auth_organization_snapshot
from procurement_management_api.permissions import _employee_directory
from procurement_management_api.product_sync.models import ProductSyncBinding
from procurement_management_api.settings.assignment_categories import assignment_categories
from procurement_management_api.settings.models import GlobalProcurementSettings
departments, employees, revision = get_auth_organization_snapshot()
active = _employee_directory(employees)
with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
    settings = GlobalProcurementSettings.objects.filter(key='global').first()
    result = {
        'settingsVersion': settings.row_version if settings else 0,
        'assignments': settings.data.get('productRules', {}).get('seriesPurchasers', []) if settings else [],
        'categories': assignment_categories(),
        'series': [{'seriesId': str(s.pk), 'name': s.name, 'sourceCategoryId': s.source_category_id,
                    'sourceCategoryLevel': s.source_category_level} for s in ProductSeries.objects.all()],
        'products': [{'status': b.status, 'sourceProductId': b.source_product_id,
                      'seriesId': str(b.catalog_product.series_id) if b.catalog_product_id and b.catalog_product.series_id else None,
                      'source': {k: b.source_snapshot.get(k) for k in ['id','revision','name','model','code','unit','categoryPath']}}
                     for b in ProductSyncBinding.objects.filter(status__in=['ready','blocked']).select_related('catalog_product')],
        'people': [{'name': p.get('rawName') or p.get('name'), 'userId': str(p.get('userId') or p.get('id')),
                    'active': str(p.get('userId') or p.get('id')) in active,
                    'roles': sorted(roles_for(str(p.get('userId') or p.get('id')), departments, employees))}
                   for p in employees if (p.get('rawName') or p.get('name')) in NAMES],
        'orgRevision': revision,
    }
    print(json.dumps(result, ensure_ascii=False))
'''.replace("NAMES", repr(names))
    completed = subprocess.run(
        ["docker", "exec", "-i", "-w", "/app", container, "python", "manage.py", "shell", "--no-imports"],
        input=source, text=True, capture_output=True, check=True, timeout=90,
    )
    return json.loads(completed.stdout)


def product_brief(product):
    return {"sourceProductId": product["sourceProductId"], "seriesId": product["seriesId"],
            "status": product["status"], **product["source"]}


def prepare(workbook, snapshot):
    sheet = workbook["Sheet2"]
    expected = ["总分类D", "二级分类D", "产品名称D", "产品生命周期", "当前负责人", "拟负责人"]
    if list(next(sheet.iter_rows(max_row=1, values_only=True))[:6]) != expected:
        raise ValueError("Sheet2 的采购分工表头变化，须人工核对")
    variants = defaultdict(list)
    for number, row in enumerate(workbook["数据"].iter_rows(min_row=2, values_only=True), 2):
        variants[tuple(text(row[i]) for i in (0, 2, 3))].append({
            "dataRow": number, "model": text(row[5]), "unit": text(row[7]), "code": text(row[8]),
        })
    categories = {row["seriesId"]: row for row in snapshot["categories"]}
    current = {row["seriesId"]: row["userId"] for row in snapshot["assignments"]}
    people = defaultdict(list)
    for person in snapshot["people"]:
        people[person["name"]].append(person)
    votes, rows = defaultdict(lambda: defaultdict(set)), []
    for number, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
        domain, old_category, name, lifecycle, old_owner, owner = map(text, values[:6])
        if not any((domain, old_category, name, owner)):
            continue
        entry = {"sheetRow": number, "domain": domain, "oldCategory": old_category,
                 "name": name, "oldOwner": old_owner, "owner": owner, "variants": []}
        for variant in variants[(domain, old_category, name)]:
            candidates, matches = [], []
            for product in snapshot["products"]:
                source = product["source"]
                path = source.get("categoryPath") or []
                if not path or text(path[0].get("name")) != domain:
                    continue
                same_name = text(source.get("name")) == name
                same_model = bool(variant["model"]) and text(source.get("model")) == variant["model"]
                same_code = bool(variant["code"]) and text(source.get("code")) == variant["code"]
                same_unit = text(source.get("unit")) == variant["unit"]
                if same_name or same_code or same_model:
                    candidates.append(product)
                if product["status"] == "ready" and product["seriesId"] in categories and (
                    same_name and same_model or same_code and same_unit and (same_name or same_model)
                ):
                    category = categories[product["seriesId"]]
                    if len(path) >= 3 and path[2].get("id") == category["sourceCategoryId"]:
                        matches.append(product)
            # Do not choose between duplicate product identities, even if names agree.
            if len(matches) == 1:
                match = matches[0]
                entry["variants"].append({**variant, "match": product_brief(match)})
                if owner:
                    votes[match["seriesId"]][owner].add(number)
            else:
                entry["variants"].append({**variant, "issue": "身份不唯一" if matches else "未精确匹配有效产品",
                                          "candidates": [product_brief(p) for p in candidates]})
        entry["matchedSeriesIds"] = sorted({v["match"]["seriesId"] for v in entry["variants"] if "match" in v})
        rows.append(entry)
    targets, conflicts = [], []
    for series_id, owners in votes.items():
        category = categories[series_id]
        evidence = [{"owner": owner, "sheetRows": sorted(source_rows)} for owner, source_rows in sorted(owners.items())]
        entry = {**category, "currentUserId": current.get(series_id), "evidence": evidence}
        if len(owners) != 1:
            conflicts.append(entry)
            continue
        name = next(iter(owners))
        matches = people[name]
        person = matches[0] if len(matches) == 1 and matches[0]["active"] else None
        targets.append({**entry, "owner": name, "userId": person["userId"] if person else None,
                        "eligibility": "ready" if person and set(person["roles"]) & {"admin", "supervisor", "purchaser"}
                        else "missing-purchasing-role" if person else "missing-or-ambiguous-active-user"})
    sort_key = lambda c: tuple(part["name"] for part in c["categoryPath"])
    targets.sort(key=sort_key)
    conflicts.sort(key=sort_key)
    return {
        "summary": {"sourceRows": len(rows), "rowsWithProposedOwner": sum(bool(r["owner"]) for r in rows),
                    "rowsWithExactProductMatch": sum(bool(r["matchedSeriesIds"]) for r in rows),
                    "sourceVariants": sum(len(r["variants"]) for r in rows),
                    "exactMatchedVariants": sum("match" in v for r in rows for v in r["variants"]),
                    "assignmentCategories": len(categories), "unambiguousCategories": len(targets),
                    "eligibleCategories": sum(t["eligibility"] == "ready" for t in targets),
                    "conflictingCategories": len(conflicts), "untouchedCategories": len(categories) - len(votes),
                    "categoriesPerProposedOwner": dict(Counter(t["owner"] for t in targets))},
        "settingsVersion": snapshot["settingsVersion"], "orgRevision": snapshot["orgRevision"],
        "people": snapshot["people"], "targets": targets, "conflicts": conflicts, "sourceRows": rows,
        "preservedExistingAssignments": snapshot["assignments"],
        "untouchedCategories": [c for key, c in categories.items() if key not in votes],
    }


def report(plan):
    s = plan["summary"]
    result = ["# Excel 采购负责人导入预检", "", f"核对时间：{plan['observedAt']}。生产配置版本：{plan['settingsVersion']}。",
              "", "状态：仅生成清单，尚未导入。正式保存继续校验现有采购岗位，不自动授予权限。",
              "", f"来源：`{plan['sourceFile']}`，采用 `Sheet2!F:F`“拟负责人”；以“数据”表型号关联当前产品，再使用三级来源分类稳定 ID。",
              "", f"SHA-256：`{plan['sourceSha256']}`。", "",
              f"共 {s['sourceRows']} 条分工记录，{s['rowsWithProposedOwner']} 条有拟负责人，{s['rowsWithExactProductMatch']} 条至少有一个型号精确匹配。",
              f"当前 {s['assignmentCategories']} 个三级分类；{s['unambiguousCategories']} 个可明确分工，{s['conflictingCategories']} 个多人冲突，{s['untouchedCategories']} 个未覆盖。",
              "", "## 人员资格", "", "| 姓名 | 当前采购角色 |", "| --- | --- |"]
    result.extend(f"| {p['name']} | {', '.join(p['roles']) or '无，尚不能保存为采购负责人'} |" for p in plan["people"])
    result += ["", "## 明确的分类分工", "", "| 三级分类完整路径 | 来源分类 ID | 拟负责人 | Sheet2 行号 |", "| --- | --- | --- | --- |"]
    for target in plan["targets"]:
        path = " / ".join(p["name"] for p in target["categoryPath"])
        result.append(f"| {path} | {target['sourceCategoryId']} | {target['owner']} | {', '.join(map(str, target['evidence'][0]['sheetRows']))} |")
    result += ["", "## 同类多人冲突（不导入）", ""]
    for conflict in plan["conflicts"]:
        result.append("- " + " / ".join(p["name"] for p in conflict["categoryPath"]) + "：" + "；".join(
            f"{e['owner']}（Sheet2 第 {', '.join(map(str, e['sheetRows']))} 行）" for e in conflict["evidence"]))
    result += ["", "## 未精确匹配与缺项", "", "以下仅记录资料差异，不据此推断产品身份或修改产品档案。",
               "", "| Sheet2 行 | 产品 | 数据表行 | 型号 | 说明 |", "| --- | --- | --- | --- | --- |"]
    for row in plan["sourceRows"]:
        if not row["variants"]:
            result.append(f"| {row['sheetRow']} | {row['name']} | — | — | 数据表无对应产品，不创建来源分类 |")
        for variant in row["variants"]:
            if "match" not in variant:
                candidates = variant["candidates"]
                hints = "；".join(f"ID {c['sourceProductId']} {c.get('name')} / {c.get('model')} / {c.get('code')} / {c.get('unit')}（{c['status']}）" for c in candidates)
                result.append(f"| {row['sheetRow']} | {row['name']} | {variant['dataRow']} | {variant['model']} | {variant['issue']}；{hints or '没有同名、同型号或同编码候选'} |")
    result += ["", "## 导入边界", "", "- 明确分工按现有采购设置服务保存，保留原配置和未覆盖分类；同类多人冲突不选择任何一人。",
               "- 原二级负责人规则继续作为历史配置保留；已审批任务分工不变。",
               "- 采购人员岗位包含普通采购业务办理权限；授予岗位是独立权限变更，未在本预检中执行。",
               "- 完整逐型号证据、稳定系列 UUID 和目标用户 ID 见同目录 plan.json。",
               "- 本次没有发布应用、修改原表、修改产品分类或新增技术债务。", ""]
    return "\n".join(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--container", default="mj_procurement_management_backend")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    workbook = openpyxl.load_workbook(args.file, read_only=True, data_only=True)
    names = sorted({text(row[5]) for row in workbook["Sheet2"].iter_rows(min_row=2, values_only=True) if text(row[5])})
    snapshot = observe(args.container, names)
    plan = {"schemaVersion": 1, "status": "prepared-not-applied", "sourceFile": str(args.file.resolve()),
            "sourceSha256": hashlib.sha256(args.file.read_bytes()).hexdigest(),
            "observedAt": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(), **prepare(workbook, snapshot)}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "report.md").write_text(report(plan), encoding="utf-8")
    print(json.dumps(plan["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
