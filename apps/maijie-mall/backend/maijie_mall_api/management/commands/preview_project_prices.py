import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from ...models import SolutionItem
from ...product_source import ProductSourceError
from ...project_price_report import build_price_completion_report
from ...views_statistics import _is_rankable_product


class Command(BaseCommand):
    help = "只读生成当前已审核方案的逐行补价差异，不修改项目、价格或版本"

    def add_arguments(self, parser):
        parser.add_argument('--project-id', action='append', type=int, default=[])
        parser.add_argument('--output', help='受限 JSON 报告路径；已有文件不会被覆盖。不传则仅输出汇总。')

    def handle(self, *args, **options):
        with transaction.atomic():
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            query = SolutionItem.objects.filter(solution__is_current=True, solution__is_deleted=False,
                solution__review_status='approved', solution__opportunity__is_deleted=False).select_related(
                    'product', 'solution__opportunity')
            if options['project_id']:
                query = query.filter(solution__opportunity_id__in=options['project_id'])
            items = [item for item in query.iterator(chunk_size=500) if _is_rankable_product(item, item.snapshot_json or {})]
        try:
            report = build_price_completion_report(items)
        except ProductSourceError as exc:
            raise CommandError(str(exc)) from exc
        if options['output']:
            output = Path(options['output']).resolve()
            try:
                with open(output, 'x', encoding='utf-8', opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
                    json.dump(report, file, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
                    file.write('\n')
            except OSError as exc:
                raise CommandError(f'差异报告未保存：{exc}') from exc
        self.stdout.write(json.dumps({key: value for key, value in report.items() if key != 'rows'}, ensure_ascii=False, indent=2))
