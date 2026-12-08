import json
import sys
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ...acceptance.procurement_data import prepare
from ...acceptance.procurement_receipts import prepare_receipts, prepare_source


class Command(BaseCommand):
    help = "预览采购联调仓储资料；--apply 在本地追加及记账"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--stage", choices=["catalog", "source", "receipts"], default="catalog")

    def handle(self, *args, **options):
        data = json.load(sys.stdin)
        if not settings.DEBUG or data.get('dataset') != 'procurement-development-v1' or data.get('version') != 1:
            raise CommandError('仅允许本地 DEBUG 环境及版本化联调清单')
        action = {'receipts': prepare_receipts, 'source': prepare_source, 'catalog': prepare}[options['stage']]
        self.stdout.write(json.dumps(action(data, apply=options["apply"]), ensure_ascii=False))
