import json
import math

from django.core.management.base import BaseCommand, CommandError

from ...warehouse_sync.history_cleanup import cleanup_history, inspect_history


class Command(BaseCommand):
    help = '库存同步历史清理；默认仅检查元数据，--apply 分批执行，不删除正式库存事实'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--budget-seconds', type=float, default=20)

    def handle(self, *args, **options):
        budget = options['budget_seconds']
        if not math.isfinite(budget) or not 0 < budget <= 60:
            raise CommandError('清理预算必须大于0且不超过60秒')
        result = cleanup_history(budget=budget) if options['apply'] else {
            'applied': False, 'candidates': inspect_history()}
        self.stdout.write(json.dumps(result, ensure_ascii=False))
        if result.get('errors'):
            raise CommandError('部分清理批次失败，已提交批次保留，详情见 JSON 摘要及日志')
