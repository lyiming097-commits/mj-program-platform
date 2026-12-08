import json
import sys
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ...development_data.repair import prepare
from ...development_data.warehouse import prepare_bindings
from ...development_data.verification import verify
from ...development_data.cases import prepare_cases, verify_cases


class Command(BaseCommand):
    help = "预览采购联调缺失关联；--apply 在本地修复"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--stage", choices=["repair", "warehouse-bindings", "verify", "cases", "cases-verify"], default="repair")

    def handle(self, *args, **options):
        data = json.load(sys.stdin)
        if not settings.DEBUG or data.get("dataset") != "procurement-development-v1" or data.get("version") != 1:
            raise CommandError("仅允许本地 DEBUG 环境及版本化联调清单")
        stage = options["stage"]
        readers = {"verify": verify, "cases-verify": verify_cases}
        writers = {"repair": prepare, "warehouse-bindings": prepare_bindings, "cases": prepare_cases}
        result = readers[stage](data) if stage in readers else writers[stage](data, apply=options["apply"])
        self.stdout.write(json.dumps(result, ensure_ascii=False))
