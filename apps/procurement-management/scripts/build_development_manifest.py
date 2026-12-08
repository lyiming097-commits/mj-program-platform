"""Freeze the procurement prototype's cross-App development identities.

This is an offline data compiler, never an integration client or database writer.
"""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid5

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "backend/procurement_management_api/prototype_seed/data/v2_3.json"
TARGET = ROOT / "backend/procurement_management_api/development_data/data/v1.json"
NAMESPACE = UUID("493aa11a-d42b-5c2c-8c74-b9be09475c70")
DATASET = "procurement-development-v1"
PAIRS = {"mj": "MJ-001", "baonuo": "BN-001", "zhixue": "ZX-001",
         "youxue": "YX-001", "dechang": "DC-001", "defeng": "DF-001"}


def supply(value):
    if value in ("自制", "内产", "make"):
        return "make"
    return "outsource" if value in ("委外", "outsource") else "buy"


def compile_manifest():
    source = json.loads(SOURCE.read_text())
    tasks = source["records"]["tasks"]
    units, people = defaultdict(set), defaultdict(set)
    for task in tasks:
        for p in task["products"]:
            units[p.get("code") or p["purchaseIdentity"]["code"]].add(p.get("unit") or "件")
    products, materials, task_specs = {}, {}, []
    for task in tasks:
        for key, role in (("buyer", "purchaser"), ("owner", "handler"), ("requester", "sales")):
            if task.get(key):
                people[task[key]].add(role)
        for key in ("sales", "maker"):
            if task["source"].get(key):
                people[task["source"][key]].add("sales")
        if task["review"].get("by"):
            people[task["review"]["by"]].add("manager")
        lines = []
        for p in task["products"]:
            original = p.get("code") or p["purchaseIdentity"]["code"]
            unit = p.get("unit") or "件"
            if len(units[original]) > 1 and units[original] != {"套", "组"}:
                raise ValueError(f"Unresolved unit conflict: {original}")
            code = f"DEV-{original}-ZU" if len(units[original]) > 1 and unit == "组" else original
            rows = source["records"]["boms"].get(original) or p.get("bom") or []
            bom = []
            for row in rows:
                material = {"code": row["code"], "name": row["name"], "unit": row.get("unit") or "件",
                            "model": row.get("model") or "", "supply": supply(row.get("attribute"))}
                previous = materials.get(row["code"])
                if previous and previous["unit"] != material["unit"]:
                    raise ValueError(f"Material unit conflict: {row['code']}")
                materials.setdefault(row["code"], material)
                bom.append({**material, "quantity": str(row.get("baseQty", row.get("usage", 1))),
                            "level": row.get("level") or ".1", "source": row})
            spec = {"code": code, "originalCode": original, "name": p["name"], "unit": unit,
                    "model": p.get("model") or "", "supply": supply(p.get("category")), "bom": bom,
                    "bomSource": "prototype-standard" if original in source["records"]["boms"] else "prototype-simplified-development"}
            if code in products and products[code]["bom"] != bom:
                raise ValueError(f"Ambiguous BOM: {code}")
            products.setdefault(code, spec)
            materials.setdefault(code, {k: spec[k] for k in ("code", "name", "unit", "model", "supply")})
            if p.get("purchaser"):
                people[p["purchaser"]].add("purchaser")
            lines.append({"sourceProductId": p["id"], "code": code, "originalCode": original,
                          "unit": unit, "purchaserName": p.get("purchaser") or task.get("buyer") or ""})
        task_specs.append({"number": task["id"], "lines": lines})
    for name, role in (("联调采购主管", "manager"), ("联调生产员", "production"), ("联调仓管员", "warehouse")):
        people[name].add(role)
    employees = [{"id": "dev-proc-" + uuid5(NAMESPACE, "person:" + name).hex,
                  "prototypeId": "prototype:" + uuid5(NAMESPACE, "person:" + name).hex,
                  "originalName": name, "name": name + "（开发）", "roles": sorted(roles)}
                 for name, roles in sorted(people.items())]
    ledger_names = {r["code"]: r["name"] for r in source["prototype"]["sourcing"]["accounts"]}
    return {"dataset": DATASET, "version": 1, "sourceSha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "developmentOnly": True, "employees": employees, "departmentId": 990000000001,
            "cases": {"ledgerCode": "MJ-001", "bomProductCode": "9.1.12.0267", "purchaseProductCode": "P-0601-02",
                      "quantity": "10", "dueDate": "2026-11-30"},
            "ledgers": [{"companyCode": company, "code": code, "name": ledger_names[code]} for company, code in PAIRS.items()],
            "products": list(products.values()), "materials": list(materials.values()), "tasks": task_specs}


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(compile_manifest(), ensure_ascii=False, indent=2) + "\n")
    print(TARGET)
