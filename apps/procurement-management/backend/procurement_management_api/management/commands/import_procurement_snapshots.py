import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from ...org_client import get_auth_organization_snapshot
from ...access.queries import AccessContext, roles_for
from ...shared.imports import import_snapshots


class Command(BaseCommand):
    help = "导入采购目录、库存、生产及仓储快照；不接受销售来源。默认预览，--apply 才写入。"

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument(
            "--actor-user-id", required=True, help="Auth 在职启用的应用管理员或采购人员 ID"
        )
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        try:
            departments, employees, revision = get_auth_organization_snapshot()
            user_id = options["actor_user_id"]
            ctx = AccessContext(
                user_id,
                user_id,
                False,
                False,
                roles_for(user_id, departments, employees),
                departments,
                employees,
                revision,
            )
            ctx.employee(user_id)
            report = import_snapshots(
                ctx, json.loads(options["file"].read_text()), apply=options["apply"]
            )
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            json.dumps(
                {"ok": True, "applied": options["apply"], "items": report},
                ensure_ascii=False,
                indent=2,
            )
        )
