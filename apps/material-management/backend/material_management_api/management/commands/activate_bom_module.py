import hashlib
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from material_management_api.bom.transfer import validate, verify_rows
from material_management_api.bom.models import BomMigrationState
from material_management_api.models import AppConfigurationRevision
from material_management_api.bom.support import freeze_revocation_key


class Command(BaseCommand):
    help = '核验冻结后的最终快照并开放新BOM写入；随后在产品档案执行activate完成入口切换'
    def add_arguments(self, parser):
        parser.add_argument('snapshot')
        parser.add_argument('--sha256', required=True)

    def handle(self, *args, **options):
        raw = Path(options['snapshot']).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        payload = json.loads(raw)
        with transaction.atomic():
            AppConfigurationRevision.objects.get_or_create(key='bom:write-owner')
            owner = AppConfigurationRevision.objects.select_for_update().get(key='bom:write-owner')
            state = BomMigrationState.objects.filter(pk=1, digest=digest).first()
            if digest != options['sha256'] or not state or not state.manifest.get('sourceFrozenAt'):
                raise CommandError('须使用旧BOM冻结后的最终快照，且摘要必须匹配迁移凭证')
            if AppConfigurationRevision.objects.filter(key=freeze_revocation_key(state.manifest['sourceFrozenAt'])).exists():
                raise CommandError('本次旧库冻结已撤销，禁止激活过期快照；须重新冻结并迁移')
            if owner.revision == 2:
                self.stdout.write('BOM module already active'); return
            verify_rows(validate(payload))
            owner.revision = 2
            owner.save(update_fields=['revision', 'updated_at'])
        self.stdout.write('BOM module active')
