"""Explicit, version-pinned maintenance; dry-run never withdraws either side."""
import json
from pathlib import Path
from uuid import UUID, uuid4

from django.core.management.base import BaseCommand, CommandError

from ...production_bridge.demand_withdrawal import build_manifest, apply_manifest
from ...shared.errors import DomainError


class Command(BaseCommand):
    help = '恢复已投递生产需求为采购草稿；默认只输出核验清单，--apply 必须指定原清单'

    def add_arguments(self, parser):
        parser.add_argument('--delivery-id', type=UUID)
        parser.add_argument('--expected-count', type=int)
        parser.add_argument('--operation-id', type=UUID)
        parser.add_argument('--actor-id', default='service:production-demand-maintenance')
        parser.add_argument('--reason')
        parser.add_argument('--manifest', type=Path)
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        try:
            if options['apply']:
                if not options['manifest']:
                    raise CommandError('--apply 必须提供 --manifest，禁止临时生成新范围')
                result = apply_manifest(json.loads(options['manifest'].read_text()))
            else:
                if not options['delivery_id'] or not options['reason'] or not options['expected_count']:
                    raise CommandError('核验必须指定 --delivery-id、--expected-count 和 --reason')
                if not 0 < options['expected_count'] <= 1000 or len(options['actor_id']) > 64:
                    raise CommandError('数量须为1至1000，操作者标识不超过64字')
                result = build_manifest(options['delivery_id'], options['expected_count'],
                    options['operation_id'] or uuid4(), options['actor_id'], options['reason'])
        except DomainError as exc:
            raise CommandError(f'{exc.code}: {exc}') from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
