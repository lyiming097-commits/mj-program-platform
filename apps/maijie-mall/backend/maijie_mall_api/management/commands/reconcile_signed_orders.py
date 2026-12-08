import json
from django.core.management.base import BaseCommand, CommandError
from maijie_mall_api.signed_order_reconciliation import reconcile_plan

class Command(BaseCommand):
    help = "预览或执行已核对的订单方案同步计划，保留旧版本和异常审核历史"
    def add_arguments(self, parser):
        parser.add_argument("plan")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup-dir", default="/app/images/admin-repairs")
    def handle(self, *args, **options):
        try:
            with open(options["plan"], encoding="utf-8") as handle:
                plan = json.load(handle)
            result = reconcile_plan(plan, apply=options["apply"], backup_dir=options["backup_dir"])
        except (ValueError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
