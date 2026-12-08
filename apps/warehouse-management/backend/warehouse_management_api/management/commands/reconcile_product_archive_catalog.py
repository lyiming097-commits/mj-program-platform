import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from ...application.errors import DomainError
from ...master_data.catalog_sync.client import load_snapshot
from ...master_data.catalog_sync.cutover import preview, apply


class Command(BaseCommand):
    help = '预检产品档案完整目录；仅 --apply --expected-digest 允许首次切换及删除无来源物料'

    def add_arguments(self,parser):
        parser.add_argument('--snapshot',help='已归档的完整来源 JSON；未指定时通过内部 API 读取')
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--expected-digest')

    def handle(self,*args,**options):
        if options['apply'] and not options['expected_digest']:
            raise CommandError('--apply 必须提供 --expected-digest')
        try:
            snapshot = json.loads(Path(options['snapshot']).read_text()) if options['snapshot'] else load_snapshot()
            report = apply(snapshot,options['expected_digest']) if options['apply'] else preview(snapshot)
        except (DomainError,ValueError,OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(report,ensure_ascii=False,default=str,indent=2))
