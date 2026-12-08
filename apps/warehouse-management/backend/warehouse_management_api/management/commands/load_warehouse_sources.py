import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from warehouse_management_api.application.actor import Actor
from warehouse_management_api.source_documents.services.snapshots import load_source_snapshot
from warehouse_management_api.companies.commands import command_company


class Command(BaseCommand):
    help = "管理员在本机导入采购/生产/销售来源快照；不执行外部同步。"

    def add_arguments(self,parser):
        parser.add_argument("kind",choices=["purchase","production","sales","outsourced"])
        parser.add_argument("file")
        parser.add_argument("--company",required=True)
        parser.add_argument("--actor-id",required=True)
        parser.add_argument("--actor-name",default="本地管理员")

    def handle(self,*args,**options):
        path=Path(options["file"])
        company=command_company(options["company"])
        if not path.is_file() or path.stat().st_size>10*1024*1024:
            raise CommandError("请输入小于10MB的 JSON 快照文件")
        try:
            data=json.loads(path.read_text(encoding="utf-8"))
            rows=data if isinstance(data,list) else [data]
            if len(rows)>2000:
                raise CommandError("单次来源快照不能超过2000张单据")
            actor=Actor(options["actor_id"],options["actor_name"],options["actor_id"],options["actor_name"])
            with transaction.atomic():
                for payload in rows:
                    if payload.get("companyId") not in (None,company.pk,str(company.pk)):
                        raise CommandError("来源快照包含其他公司")
                    load_source_snapshot(options["kind"],{**payload,"companyId":str(company.pk)},actor=actor)
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"已导入 {len(rows)} 张来源快照"))
