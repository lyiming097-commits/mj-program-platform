"""Read authoritative identities and BOMs; all remote calls are read-only."""
from django.core.management.base import CommandError

from ...access.models import BusinessRoleRule
from ...access.queries import AccessContext, roles_for
from ...bom.calculation_services import _flatten_tree
from ...bom.product_archive_client import ProductArchiveClient
from ...catalogs.directory_client import company_subject
from ...material_sync.runner import ensure_materials
from ...material_sync.queries import resolve_materials
from ...models import AppConfigurationRevision
from ...org_client import get_auth_organization_snapshot
from .common import DATASET


def read_sources(product_code, people, subject_id):
    departments, employees, revision = get_auth_organization_snapshot()
    available = {row["userId"] for row in employees}
    missing = set(people.values()) - available
    if missing:
        raise CommandError("Auth 中缺少有效员工，请通过人员参数指定现有员工：" + "、".join(sorted(missing)))
    subject = company_subject(subject_id)
    result = ProductArchiveClient().get_boms(kingdee_codes=[product_code], fresh_only=True)
    entry = next((row for row in result.payload["items"]
                  if row["product"]["kingdeeCode"] == product_code), None)
    if not entry or not entry.get("bom") or result.stale:
        raise CommandError("指定产品没有可用的新鲜 BOM；请指定现有产品档案编码")
    rows = _flatten_tree(entry["bom"]["treeRows"])
    parents = {row["parentSourceNodeId"] for row in rows}
    leaves = [row for row in rows if row["sourceNodeId"] not in parents]
    if not leaves or any(row["supplyType"] not in {"外购", "自制"} for row in leaves):
        raise CommandError("本闭环案例需要仅含外购、自制末级物料的 BOM；委外须通过仓储正式协同另行联调")
    if not any(row["supplyType"] == "自制" for row in leaves):
        raise CommandError("本闭环案例需要至少一个自制末级物料，以覆盖车间生产")
    return {"departments": departments, "employees": employees, "orgRevision": revision,
            "people": people, "subject": subject, "product": entry["product"],
            "bom": entry["bom"], "rows": rows}


def prepare_contexts(source):
    changed = False
    for role, user in source["people"].items():
        _, created = BusinessRoleRule.objects.get_or_create(role="purchaser", scope_type="employee", target_id=user,
            defaults={"target_name": next(row["name"] for row in source["employees"] if row["userId"] == user),
                      "created_by_user_id": DATASET})
        changed |= created
    if changed:
        revision, _ = AppConfigurationRevision.objects.get_or_create(key="business-roles")
        revision.revision += 1
        revision.save()
    contexts = {}
    for role, user in source["people"].items():
        contexts[role] = AccessContext(user, user, False, False,
            roles_for(user, source["departments"], source["employees"]),
            source["departments"], source["employees"], source["orgRevision"])
        contexts[role].employee(user, business=True)
    return contexts


def sync_materials(source):
    sync = ensure_materials(source["rows"])
    _, issues, _ = resolve_materials(source["rows"], lock=True)
    if sync["status"] != "ready" or issues:
        raise CommandError("采购物料同步受阻：" + "；".join([sync.get("message", "")] + [row["message"] for row in issues]))
