from django.core.management.base import BaseCommand, CommandError
import hashlib
import json
from pathlib import Path
from ...maintenance.prepurchase_cutover import prepare, apply


class Command(BaseCommand):
    help = '生成逐记录清理清单及附件归档；仅在预览确认后的停写切换执行指定摘要'

    def add_arguments(self, parser):
        parser.add_argument('--output', required=True)
        parser.add_argument('--apply-digest')
        parser.add_argument('--operator')
        parser.add_argument('--writes-paused', action='store_true')
        parser.add_argument('--database-backup-evidence')

    def handle(self, **options):
        if options['apply_digest']:
            if not options['writes_paused']:
                raise CommandError('正式应用前必须暂停业务写入和相关 worker')
            evidence = options['database_backup_evidence']
            if not evidence:
                raise CommandError('须提供本次最终数据库备份的校验证据，拒绝无备份清理')
            from ...maintenance.prepurchase_cutover import validate_destination
            evidence = validate_destination(Path(evidence))
            item = json.loads(evidence.read_text())['procurement-management']
            backup = validate_destination(Path(item['path']))
            digest = hashlib.sha256()
            with backup.open('rb') as source:
                for chunk in iter(lambda: source.read(8*1024*1024), b''):
                    digest.update(chunk)
            if not item.get('verified') or backup.stat().st_size != item['bytes'] or digest.hexdigest() != item['sha256']:
                raise CommandError('数据库备份不可读或摘要不一致，拒绝清理')
            result = apply(options['output'], options['apply_digest'], options['operator'])
            self.stdout.write(str(result))
        else:
            result = prepare(options['output'])
            self.stdout.write(f"清单 {result['sha256']}；阻塞 {len(result['blockers'])}；未删除数据")
