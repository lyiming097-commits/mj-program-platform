import json
import time

from django.core.management.base import BaseCommand, CommandError
from crm_api.crm.customer_completion import visit_time
from crm_api.crm.customer_completion_notifications import dispatch


class Command(BaseCommand):
    help = "客户20/40/60/80%补全提醒；默认只读预演，--send发送，--watch持续每5分钟检查"

    def add_arguments(self, parser):
        parser.add_argument("--since", required=True, help="提醒生效时间，早于此时的拜访不追溯发送")
        parser.add_argument("--send", action="store_true")
        parser.add_argument("--watch", action="store_true")

    def handle(self, *args, **options):
        since = visit_time(options["since"])
        if since is None:
            raise CommandError("生效时间格式错误，例如2026-11-10T09:00:00+08:00")
        while True:
            self.stdout.write(json.dumps(dispatch(since=since, send=options["send"]), ensure_ascii=False))
            if not options["watch"]:
                return
            time.sleep(300)
