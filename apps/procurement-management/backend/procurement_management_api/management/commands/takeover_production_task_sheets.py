import json
from pathlib import Path
from types import SimpleNamespace
from django.core.management.base import BaseCommand,CommandError
from ...task_handoff.takeover import inventory,apply


class Command(BaseCommand):
    help='默认输出生产接管清单；--apply --manifest 按已固定、未变化的清单接管；未下发草稿不自动发送'
    def add_arguments(self,parser):
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--manifest')
        parser.add_argument('--user-id')
    def handle(self,*args,**options):
        if not options['apply']:
            result=inventory()
        else:
            if not options['manifest'] or not options['user_id']:raise CommandError('--apply 必须指定固定清单和实际操作者 --user-id')
            from ...access.queries import AccessContext, roles_for
            from ...org_client import get_auth_organization_snapshot
            snapshot=get_auth_organization_snapshot()
            departments,employees,revision=snapshot
            ctx=AccessContext(options['user_id'],options['user_id'],False,False,roles_for(options['user_id'],departments,employees),departments,employees,revision)
            ctx.require_business()
            result=apply(ctx,json.loads(Path(options['manifest']).read_text()))
        self.stdout.write(json.dumps(result,ensure_ascii=False,default=str))
