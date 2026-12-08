import json

from django.core.management.base import BaseCommand, CommandError
from maijie_mall_api.anomaly_review_carryover import carry_over_reviews


class Command(BaseCommand):
    help = "数据校正专用：将原异常审核承接至同一版本链的当前方案，保留原审核及撤销状态"

    def add_arguments(self, parser):
        parser.add_argument("plan")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--backup-dir", default="/app/images/admin-repairs")

    def handle(self, *args, **options):
        try:
            with open(options["plan"], encoding="utf-8") as handle:
                plan = json.load(handle)
            result = carry_over_reviews(plan, apply=options["apply"], backup_dir=options["backup_dir"])
        except (ValueError, KeyError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
