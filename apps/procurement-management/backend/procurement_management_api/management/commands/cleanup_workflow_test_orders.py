"""Freeze a manifest by default. Apply a single resumable stage from that manifest."""
import json
import sys
from uuid import UUID, uuid4

from django.core.management.base import BaseCommand, CommandError

from ...maintenance import flow_test_cleanup as cleanup


class Command(BaseCommand):
    help = '清理已核对的采购流程节点测试订单。默认只输出清单。'

    def add_arguments(self, parser):
        parser.add_argument('--operation-id', type=UUID)
        parser.add_argument('--apply', choices=('delete', 'withdraw', 'finish', 'prune-unissued'))
        parser.add_argument('--expect-sha')

    def handle(self, *args, **options):
        operation = options['operation_id']
        if options['apply']:
            if not operation or not options['expect_sha']:
                raise CommandError('执行时必须提供原操作号、清单摘要，并从标准输入传入原清单')
            result = cleanup.apply(json.load(sys.stdin), options['expect_sha'], operation, options['apply'])
        else:
            result = cleanup.manifest(operation or uuid4())
        self.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True))
