"""One-off, explicit maintenance import. Preview by default; no synthetic authority."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from procurement_management_api.access.queries import AccessContext, roles_for
from procurement_management_api.org_client import get_auth_organization_snapshot
from procurement_management_api.supplier_relations.supply_imports import apply_import, projection, undo_import


class Command(BaseCommand):
    help = "预检／导入／撤销全账套共享供应商物料；操作人必须是 Auth 中的真实采购应用管理员"

    def add_arguments(self, parser):
        parser.add_argument("--manifest", type=Path)
        parser.add_argument("--actor-user-id", required=True)
        parser.add_argument("--actor-name", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expected-projection")
        parser.add_argument("--undo-batch")

    def handle(self, *args, **options):
        departments, employees, revision = get_auth_organization_snapshot()
        user_id = options["actor_user_id"]
        matches = [employee for employee in employees if str(employee.get("userId")) == user_id]
        if len(matches) != 1 or (matches[0].get("rawName") or matches[0].get("name")) != options["actor_name"]:
            raise CommandError("操作人 ID 与真实员工姓名不一致")
        roles = roles_for(user_id, departments, employees)
        if "admin" not in roles:
            raise CommandError("操作人的采购应用管理员权限已失效")
        ctx = AccessContext(user_id, user_id, False, False, roles, departments, employees, revision)
        ctx.employee(user_id)
        if options["undo_batch"]:
            if not options["apply"] or options["manifest"]:
                raise CommandError("撤销须显式 --apply，且不能同时指定导入文件")
            result = undo_import(ctx, options["undo_batch"])
        else:
            if not options["manifest"]:
                raise CommandError("必须指定 --manifest")
            manifest = json.loads(options["manifest"].read_text())
            result = apply_import(ctx, manifest, options["expected_projection"]) if options["apply"] else projection(ctx, manifest)
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
