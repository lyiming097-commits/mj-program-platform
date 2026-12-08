import json

from django.core.management.base import BaseCommand

from ...development_data.outsourcing.runner import prepare, verify


class Command(BaseCommand):
    help = "增量补齐委外合同及关联开发场景；默认事务预演，--apply 保留，--verify 只读检查"

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--apply", action="store_true")
        group.add_argument("--verify", action="store_true")

    def handle(self, *args, **options):
        result = verify() if options["verify"] else prepare(apply=options["apply"],
            progress=lambda message: self.stderr.write(message))
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
