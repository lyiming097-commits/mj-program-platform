"""Only verified external identities can be linked; default is a read-only report."""
import json
from django.core.management.base import BaseCommand
from django.db import transaction
from ...task_handoff.models import ReceivedProductionLine
from ...production_bridge.models import ProductionIncomingBatch
from ...master_tasks.ingress import link_received, link_batch, identity
from ...workshops.aps.models import APSMutex


class Command(BaseCommand):
    help = '总任务历史关联清单；默认只读，--apply 幂等补充关联，不创建执行或重发任务'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--after', default='')
        parser.add_argument('--limit', type=int, default=200)
        parser.add_argument('--kind', choices=['lines', 'batches'], default='lines')

    def handle(self, *args, **options):
        model = ReceivedProductionLine if options['kind'] == 'lines' else ProductionIncomingBatch
        query = model.objects.order_by('pk')
        if options['after']: query = query.filter(pk__gt=options['after'])
        results = []
        for row in query[:max(1, min(2000, options['limit']))]:
            try:
                if options['kind'] == 'lines':
                    raw, sheet = row.payload, row.sheet
                    valid = row.active and row.dispatch.status in ('received', 'withdrawing')
                    key = dict(sourceApp=sheet.source_app, sourceLedgerId=str(sheet.source_ledger_id), sourceOrderId=sheet.header['taskId'], sourceProductId=raw['productId'])
                else:
                    raw = row.binding.payload
                    valid = row.status == 'active' and row.binding.product.task.status not in ('cancelled', 'archived')
                    key = dict(sourceApp='procurement-management', sourceLedgerId=raw['ledgerId'], sourceOrderId=raw['taskId'], sourceProductId=raw['productId'])
                identity(key)
                reason = '' if valid else '已撤回、非有效接收或来源已结束，不回填'
                if options['apply'] and valid:
                    with transaction.atomic():
                        APSMutex.objects.get_or_create(key='shared')
                        APSMutex.objects.select_for_update().get(key='shared')
                        # Re-read after locking to prevent resurrecting a concurrent withdrawal.
                        current = model.objects.get(pk=row.pk)
                        if options['kind'] == 'lines':
                            valid = current.active and current.dispatch.status in ('received', 'withdrawing')
                            if valid: link_received(current)
                        else:
                            valid = current.status == 'active' and current.binding.product.task.status not in ('cancelled', 'archived')
                            if valid: link_batch(current)
                        if not valid: reason = '锁定后来源已撤回或状态已变化，不回填'
                results.append({'id': str(row.pk), 'eligible': valid, 'applied': bool(options['apply'] and valid), 'reason': reason, 'source': key})
            except Exception as exc:
                results.append({'id': str(row.pk), 'eligible': False, 'applied': False, 'reason': str(exc)})
        self.stdout.write(json.dumps({'kind': options['kind'], 'readOnly': not options['apply'], 'items': results,
            'nextAfter': str(results[-1]['id']) if results else None}, ensure_ascii=False))
