"""Export the BOM ownership boundary from a consistent, read-only snapshot."""
import hashlib
import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from datetime import date, datetime
from decimal import Decimal
import subprocess
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from product_archive import models

COLLECTIONS = {
    'materials': 'ProductArchiveBaseBomMaterial', 'boms': 'ProductArchiveStandardBom',
    'nodes': 'ProductArchiveStandardBomNode', 'combinations': 'ProductArchiveProductBomCombination',
    'combinationItems': 'ProductArchiveProductBomCombinationItem', 'groups': 'ProductArchiveBomGroup',
    'permissions': 'ProductArchiveBomPermission',
}


def snapshot():
    from product_archive import views
    with transaction.atomic():
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        data = {key:list(getattr(models,name).objects.order_by('pk').values()) for key,name in COLLECTIONS.items()}
        data['products'] = []
        for product in models.ProductArchiveProduct.objects.order_by('pk'):
            payload = views.product_directory_to_dict(product)
            data['products'].append({'id':product.pk, 'name':product.name, 'model':product.model,
                'product_domain':product.product_domain, 'kingdee_code':views.product_kingdee_code(product),
                'payload':payload, 'source_revision':views.item_revision(product),
                'created_at':product.created_at, 'updated_at':product.updated_at, 'deleted_at':product.deleted_at})
        data['history'] = list(models.ProductArchiveHistory.objects.filter(
            Q(target_type__in=['baseBom','baseBomMaterial']) | Q(action__icontains='BOM')
        ).order_by('pk').values())
        data['administratorScopes'] = views.automatic_bom_administrator_scopes()
        data['configurationRevisions'] = list(models.ProductArchiveConfigurationRevision.objects.filter(
            key__in=[views.PRODUCT_BOM_GROUP_CONFIGURATION_KEY,views.PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY]).values('key','revision'))
        from product_archive.bom_split import OWNER_KEY
        owner = models.ProductArchiveConfigurationRevision.objects.filter(key=OWNER_KEY).first()
        data.update(schema='bom-module-transfer-v1', exportedAt=timezone.now().isoformat(),
            sourceFrozenAt=owner.updated_at.isoformat() if owner and owner.revision == 2 else None)
        return data


def exact_json(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f'Unsupported snapshot value: {type(value).__name__}')


def verify_backup_mount(path):
    existing = path
    while not existing.exists():
        existing = existing.parent
    try:
        subprocess.run(
            ['/usr/bin/python3', '/usr/local/sbin/mj-backup-storage-check', str(existing)],
            capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CommandError('备份存储池挂载不匹配，禁止写入系统盘') from exc


class Command(BaseCommand):
    help = '只读导出完整BOM模块；输出文件必须位于平台新盘备份目录'
    def add_arguments(self, parser):
        parser.add_argument('output')
    def handle(self, *args, **options):
        path=Path(options['output']).resolve()
        if not any(path.is_relative_to(root) for root in [
            '/data/disk1/backups', '/data/backup-pool', '/usr/local/mj_program_platform/backups',
        ]):
            raise CommandError('导出文件须写入已挂载的备份存储池目录')
        verify_backup_mount(path.parent)
        if path.exists():
            raise CommandError('输出文件已存在，不覆盖已有快照')
        raw=json.dumps(snapshot(),default=exact_json,ensure_ascii=False,sort_keys=True).encode()
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as out:
            path.chmod(0o600);out.write(raw)
        self.stdout.write(json.dumps({'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}))
