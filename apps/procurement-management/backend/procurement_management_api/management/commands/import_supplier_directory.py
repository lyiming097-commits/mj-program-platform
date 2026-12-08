import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ...access.queries import AccessContext, roles_for
from ...catalogs.directory_client import company_subjects
from ...org_client import get_auth_organization_snapshot
from ...supplier_relations.directory_import import apply, build_plan, revert, review
from ...supplier_relations.directory_workbooks import SOURCES, read_workbooks


class Command(BaseCommand):
    help = "演练／导入三家供应商名录。仅管理员可以按确认摘要提交或撤回。"

    def add_arguments(self, parser):
        parser.add_argument("input_dir", nargs="?", type=Path)
        parser.add_argument("--actor-user-id")
        parser.add_argument("--apply-digest")
        parser.add_argument("--revert-batch")

    def handle(self, *args, **options):
        try:
            if options["revert_batch"] and (options["apply_digest"] or options["input_dir"]):
                raise ValueError("撤回应单独执行")
            actor = None
            if options["apply_digest"] or options["revert_batch"]:
                user = options["actor_user_id"]
                if not user:
                    raise ValueError("写入须提供实际采购应用管理员工号")
                departments, employees, rev = get_auth_organization_snapshot()
                actor = AccessContext(user, user, False, False, roles_for(user, departments, employees),
                                      departments, employees, rev)
                actor.employee(user)
                if not actor.can_manage_settings:
                    raise ValueError("需要采购应用管理员权限")
            if options["revert_batch"]:
                result = revert(actor, options["revert_batch"])
            else:
                if not options["input_dir"]:
                    raise ValueError("请指定三个原始文件所在目录")
                files, rows = read_workbooks(options["input_dir"])
                if options["apply_digest"]:
                    for _, _, subject, name in SOURCES:
                        matches = [row for row in company_subjects(name) if row.get("companyName") == name]
                        if len(matches) != 1 or str(matches[0]["id"]) != subject:
                            raise ValueError(f"{name} 主体映射已变化，请重新核对")
                    result = apply(actor, files, rows, options["apply_digest"])
                else:
                    result = review(build_plan(files, rows))
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
