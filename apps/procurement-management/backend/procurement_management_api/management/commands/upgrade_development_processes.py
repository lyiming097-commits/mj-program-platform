import json

from django.core.management.base import BaseCommand

from ...development_data.process_upgrade.runner import run, verify


class Command(BaseCommand):
    help = '仅升级明确标识的采购开发任务到逐工序算法；默认只读预检，保留旧计划和执行事实'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--verify', action='store_true')
        parser.add_argument('--estimated-unit-hours', default='0.2')
        parser.add_argument('--expected-signature')

    def handle(self, *args, **options):
        result = verify() if options['verify'] else run(apply=options['apply'],
            estimated_unit_hours=options['estimated_unit_hours'], expected_signature=options['expected_signature'])
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
