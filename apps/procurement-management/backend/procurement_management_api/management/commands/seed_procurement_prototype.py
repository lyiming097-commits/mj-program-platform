import json

from django.core.management.base import BaseCommand
from ...prototype_seed.services import seed_prototype


class Command(BaseCommand):
    help = "显式导入 V2.3 原型样例（仅开发环境）；默认完整预览并回滚。重复执行不覆盖编辑。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="持久化到当前采购开发数据库")

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(seed_prototype(apply=options["apply"]), ensure_ascii=False))
