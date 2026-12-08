"""Read existing Auth/product records for procurement-only prototype repairs."""
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import CommandError

from ..bom.calculation_services import _flatten_tree
from ..bom.product_archive_client import ProductArchiveClient
from ..access.queries import department_scope
from ..catalogs.directory_client import company_subjects
from ..org_client import get_auth_organization_snapshot
from ..permissions import _employee_directory
from .full_cycle.common import DEFAULT_PEOPLE

DEFAULT_USERS = {**DEFAULT_PEOPLE, "sales": "demo-user-hemin"}
# Explicit procurement classifications of the three coded V2.3 sample products.
# These do not assert that a matching product/BOM exists upstream.
SERIES_CODES = {"9.1.12.0202": "series-020", "9.1.12.0267": "series-008", "9.1.10.0081": "series-018"}


def read_current_sources(users=None):
    if not settings.DEBUG:
        raise CommandError("原型数据修复仅允许 DEBUG 开发环境")
    users = {**DEFAULT_USERS, **(users or {})}
    departments, employees, revision = get_auth_organization_snapshot()
    directory = _employee_directory(employees)
    missing = set(users.values()) - directory.keys()
    if missing:
        raise CommandError("Auth 中缺少有效员工：" + "、".join(sorted(missing)))
    data = json.loads((Path(__file__).parent / "data/v1.json").read_text())
    people = []
    for old in data["employees"]:
        role = next((role for role in ("purchaser", "handler", "sales", "manager", "finance", "production")
                     if role in old["roles"]), None)
        if not role:
            continue  # No Auth warehouse users or warehouse roles are created.
        employee = directory[users[role]]
        person = {**old, "id": users[role], "name": employee.get("rawName") or employee["name"]}
        people.extend([person, {**person, "prototypeId": old["id"]}])
    data["employees"] = people
    department_ids, _ = department_scope(directory[users["purchaser"]], departments)
    department = next((row for row in departments if str(row.get("deptId") or row.get("id")) in department_ids), None)
    if not department:
        raise CommandError("所选采购人员没有有效 Auth 部门")
    data.update(departmentId=str(department.get("deptId") or department["id"]), departmentName=department["name"])
    subjects = company_subjects()
    entities = []
    for ledger in data["ledgers"]:
        matches = [row for row in subjects if row["companyName"] in (ledger["name"], ledger["name"] + "（开发联调）")]
        if len(matches) != 1:
            raise CommandError(f"账套主体不能唯一匹配，未自动改绑：{ledger['name']}")
        entities.append({"ledgerCode": ledger["code"], "id": str(matches[0]["id"]), "subject": matches[0]})
    data["auth"] = {"entities": entities}
    for spec in data["products"]:
        if spec["code"] in SERIES_CODES:
            spec["seriesCode"] = SERIES_CODES[spec["code"]]
    client, entries = ProductArchiveClient(), {}
    codes = sorted({spec["code"] for spec in data["products"]})
    for start in range(0, len(codes), 30):
        result = client.get_boms(kingdee_codes=codes[start:start + 30], fresh_only=True)
        if result.stale:
            raise CommandError("不能使用过期产品档案修复开发数据")
        entries.update({row["product"]["kingdeeCode"]: row for row in result.payload["items"]})
    rows = [row for entry in entries.values() if entry.get("bom")
            for row in _flatten_tree(entry["bom"]["treeRows"])]
    ids = {int(row["materialId"]) for row in rows if str(row.get("materialId") or "").isdigit()}
    materials, cursor, until = [], None, None
    while ids:
        result = client.get_materials({"materialIds": ",".join(map(str, sorted(ids))),
                                       "cursor": cursor, "syncUntil": until, "limit": 500})
        materials.extend(result.payload["items"])
        cursor, until = result.payload["nextCursor"], result.payload["syncUntil"]
        if not cursor:
            break
    if {int(row["id"]) for row in materials} != ids:
        raise CommandError("产品档案未返回全部所需 BOM 物料，未写入修复")
    return {"data": data, "departments": departments, "employees": employees, "revision": revision,
            "users": users, "entries": entries, "bomRows": rows, "materials": materials}
