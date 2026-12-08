import json

from django.core.management.base import BaseCommand

from ...development_data.scenarios.runner import prepare, verify


class Command(BaseCommand):
    help = "增量补齐采购操作场景；默认完整事务预演回滚，--apply 保留开发数据"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--verify", action="store_true")

    def handle(self, *args, **options):
        result = verify() if options["verify"] else prepare(apply=options["apply"],
            progress=lambda message: self.stderr.write(message))
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
