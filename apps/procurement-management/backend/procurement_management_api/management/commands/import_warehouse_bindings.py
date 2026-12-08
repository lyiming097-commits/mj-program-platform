import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from ...warehouse_sync.mappings import import_bindings


class Command(BaseCommand):
    help = '导入历史仓储映射：默认预览，--apply 才保存；禁止猜测或覆盖冲突关联'

    def add_arguments(self, parser):
        parser.add_argument('file')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        try:
            rows = json.loads(Path(options['file']).read_text())
            result = import_bindings(rows, apply=options['apply'])
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
