"""Batch, resumable initialization; no issue facts or manual dates are rewritten."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db.models import F
from ...production.models import ProductionOrder
from ...workshops.arrival_refresh import enqueue, tick


class Command(BaseCommand):
    help='初始化未完成本地生产自动到料日期；默认只输出候选，--apply 分批登记刷新'

    def add_arguments(self,parser):
        parser.add_argument('--apply',action='store_true')
        parser.add_argument('--batch-size',type=int,default=100)
        parser.add_argument('--after',default='')
        parser.add_argument('--process',action='store_true')

    def handle(self,*args,**options):
        size=options['batch_size']
        if not 1<=size<=1000:raise CommandError('batch-size 须在 1 至 1000 之间')
        query=ProductionOrder.objects.filter(progress_authority='local',external_revision__isnull=True,
            lines__completed_quantity__lt=F('lines__quantity')).exclude(status__in=['draft','cancelled','completed']).order_by('pk')
        if options['after']:query=query.filter(pk__gt=options['after'])
        total=query.values('pk').distinct().count()
        rows=list(query.values('pk','task_id').distinct()[:size])
        if options['apply']:
            from django.db import transaction
            with transaction.atomic():
                for task_id in {row['task_id'] for row in rows}:enqueue(task_id)
        completed=tick(limit=size) if options['apply'] and options['process'] else 0
        self.stdout.write(json.dumps({'apply':options['apply'],'candidateOrders':total,'batchOrders':len(rows),
            'queuedTasks':len({row['task_id'] for row in rows}) if options['apply'] else 0,
            'processedTasks':completed,'nextAfter':str(rows[-1]['pk']) if rows else None,
            'hasMore':total>len(rows)},ensure_ascii=False))
