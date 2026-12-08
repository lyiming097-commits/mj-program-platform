import json
from django.core.management.base import BaseCommand
from ...prototype_seed.workshops import seed_workshops


class Command(BaseCommand):
    help = "显式导入 V2.3 车间配置、装配来源及只读历史事实；默认预览并回滚。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(seed_workshops(apply=options["apply"]), ensure_ascii=False))
