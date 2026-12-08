import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from warehouse_management_api.acceptance.service import acceptance_status, initialize_acceptance
from warehouse_management_api.application.actor import Actor
from warehouse_management_api.application.errors import DomainError
from warehouse_management_api.companies.commands import command_company


class Command(BaseCommand):
    help = "预览本地验收数据；--apply 显式初始化，不清库、不覆盖，重复执行不改变业务数据。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--latest-prototype", action="store_true",help="显式追加最新原型流程的独立验收来源，不覆盖已有数据")
        parser.add_argument("--company",default="mj")
        parser.add_argument("--date", type=date.fromisoformat, default=timezone.localdate())
        parser.add_argument("--actor-id", default="warehouse-local-acceptance")
        parser.add_argument("--actor-name", default="本地验收")

    def handle(self, *args, **options):
        try:
            company=command_company(options["company"])
            if options["apply"]:
                actor = Actor(options["actor_id"], options["actor_name"], options["actor_id"], options["actor_name"])
                if not actor.user_id.strip():
                    raise CommandError("操作者 ID 必填")
                result = initialize_acceptance(actor=actor, day=options["date"],company=company)
                if options['latest_prototype']:
                    from warehouse_management_api.acceptance.latest_sources import initialize_latest_sources
                    result['latestPrototype']=initialize_latest_sources(company=company,actor=actor,day=options['date'])
            else:
                result = {**acceptance_status(company=company), "preview": True, "businessDate": options["date"].isoformat()}
        except DomainError as exc:
            raise CommandError(f"{exc.code}: {exc.message}") from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False))
