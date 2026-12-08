import hashlib
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from material_management_api.bom.transfer import validate, verify_rows
from material_management_api.bom.models import BomMigrationState


class Command(BaseCommand):
    help = '只读逐字段核对刚迁入的BOM快照；正式启用后数据可编辑，不再要求等于初始快照'
    def add_arguments(self, parser):
        parser.add_argument('snapshot')
        parser.add_argument('--sha256', required=True)

    def handle(self, *args, **options):
        raw = Path(options['snapshot']).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != options['sha256'] or not BomMigrationState.objects.filter(pk=1, digest=digest).exists():
            raise CommandError('迁移凭证或文件摘要不匹配')
        counts = verify_rows(validate(json.loads(raw)))
        self.stdout.write(json.dumps({'verified': True, 'sha256': digest, 'counts': counts}, ensure_ascii=False))
