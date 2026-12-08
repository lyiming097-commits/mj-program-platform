"""Consume a product API export; never connect to another App's database."""
from datetime import date
import json
from pathlib import Path
import sys

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from warehouse_management_api.application.actor import Actor
from warehouse_management_api.application.errors import DomainError
from warehouse_management_api.development_data.product_demo.service import initialize_product_demo


class Command(BaseCommand):
    help = '按产品档案 API 快照预览本地模拟展示数据；--apply 才追加，不覆盖或重复记账。'

    def add_arguments(self, parser):
        parser.add_argument('--catalog', required=True, help='授权 API 导出的产品 JSON 数组，- 表示标准输入')
        parser.add_argument('--companies', nargs='+', required=True, help='明确的已有公司编码')
        parser.add_argument('--date', type=date.fromisoformat, default=timezone.localdate())
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        try:
            payload = json.load(sys.stdin) if options['catalog'] == '-' else json.loads(Path(options['catalog']).read_text(encoding='utf-8'))
            result = initialize_product_demo(products=payload, company_codes=options['companies'],
                day=options['date'], actor=Actor('warehouse-local-demo', '模拟展示', 'warehouse-local-demo', '模拟展示'),
                apply=options['apply'])
        except (OSError, ValueError) as exc:
            raise CommandError('产品快照无法读取或 JSON／日期无效') from exc
        except DomainError as exc:
            raise CommandError(f'{exc.code}: {exc.message}') from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False))
