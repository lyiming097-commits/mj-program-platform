import json
from django.core.management.base import BaseCommand
from django.db import transaction
from ...tasks.models import TaskProduct, ProcurementTask
from ...tasks.receipts import product_received
from ...catalogs.models import Ledger
from ...master_tasks.services import mark, refresh


class Command(BaseCommand):
    help = '确认备料的总任务同步清单；默认只读，--apply 仅投递需求，不下发任务单'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--after', default='')
        parser.add_argument('--limit', type=int, default=200)

    def handle(self, *args, **options):
        rows = TaskProduct.objects.filter(bom_runs__confirmed_at__isnull=False).distinct().select_related('task').order_by('pk')
        if options['after']: rows = rows.filter(pk__gt=options['after'])
        results = []
        for row in rows[:max(1, min(2000, options['limit']))]:
            valid = product_received(row) and row.task.status in ('received', 'running', 'partially_received')
            result = {'id': str(row.pk), 'orderId': str(row.task_id), 'eligible': valid,
                'reason': '' if valid else '未接收、已撤回或来源已结束，不回填', 'applied': False}
            if options['apply'] and valid:
                try:
                    with transaction.atomic():
                        Ledger.objects.select_for_update().get(pk=row.ledger_id)
                        current = ProcurementTask.objects.select_for_update().get(pk=row.task_id)
                        if current.status not in ('received', 'running', 'partially_received'): raise ValueError('来源状态已变化')
                        source = mark(row)
                        result['sync'] = refresh(source.pk)
                        result['applied'] = True
                except Exception as exc: result['reason'] = str(exc)
            results.append(result)
        self.stdout.write(json.dumps({'readOnly': not options['apply'], 'items': results,
            'nextAfter': results[-1]['id'] if results else None}, ensure_ascii=False))
