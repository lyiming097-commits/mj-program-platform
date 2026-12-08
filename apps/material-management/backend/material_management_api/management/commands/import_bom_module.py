import hashlib
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from material_management_api.bom.transfer import transfer


class Command(BaseCommand):
    help='校验或一次性迁入完整BOM模块；默认只读校验，--apply 才写入本应用独立表'
    def add_arguments(self, parser):
        parser.add_argument('snapshot');parser.add_argument('--sha256',required=True);parser.add_argument('--apply',action='store_true')
    def handle(self,*args,**options):
        raw=Path(options['snapshot']).read_bytes();digest=hashlib.sha256(raw).hexdigest()
        if digest!=options['sha256']:raise CommandError('快照SHA-256不匹配')
        try:payload=json.loads(raw)
        except ValueError:raise CommandError('快照JSON无效') from None
        self.stdout.write(json.dumps(transfer(payload,digest,options['apply']),ensure_ascii=False))
