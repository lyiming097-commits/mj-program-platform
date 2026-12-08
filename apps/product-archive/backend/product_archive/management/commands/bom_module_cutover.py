"""Explicit cutover after preview acceptance, final backup, import and validation."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from product_archive.models import ProductArchiveConfigurationRevision
from product_archive import bom_split


class Command(BaseCommand):
    help='BOM迁移切换：freeze 冻结旧写入；activate 验证新库摘要后接管；cancel-freeze 仅撤销未完成的冻结'
    def add_arguments(self,parser):
        parser.add_argument('action',choices=['status','freeze','activate','cancel-freeze'])
        parser.add_argument('--sha256')
    def handle(self,*args,**options):
        action=options['action']
        if action=='status':self.stdout.write(str(bom_split.owner_state()));return
        with transaction.atomic():
            ProductArchiveConfigurationRevision.objects.get_or_create(key=bom_split.OWNER_KEY,defaults={'revision':1})
            state=ProductArchiveConfigurationRevision.objects.select_for_update().get(key=bom_split.OWNER_KEY)
            if state.revision==3:raise CommandError('新系统已接管，禁止自动回退到旧数据')
            if action=='freeze':
                if state.revision == 2:
                    self.stdout.write('BOM owner state: 2'); return
                state.revision=2
            elif action=='cancel-freeze':
                if state.revision != 2: raise CommandError('旧BOM当前未冻结')
                frozen_at = state.updated_at.isoformat()
                try: target=bom_split.internal_request('revoke-freeze/', data={'sourceFrozenAt': frozen_at})
                except bom_split.BomServiceUnavailable as exc: raise CommandError('无法确认新系统写入状态，未解除冻结：'+str(exc)) from None
                if target.get('revoked') is not True or target.get('sourceFrozenAt') != frozen_at:
                    raise CommandError('新系统未确认撤销本次冻结，禁止回退旧库')
                state.revision=1
            elif action=='activate':
                if state.revision!=2:raise CommandError('须先冻结旧BOM写入，再导出最终快照')
                if not options['sha256']:raise CommandError('须提供已核验最终快照的SHA-256')
                try:target=bom_split.internal_request('status/')
                except bom_split.BomServiceUnavailable as exc:raise CommandError(str(exc)) from None
                if not target.get('active'):raise CommandError('新系统尚未核验并开放写入')
                if target.get('digest')!=options['sha256']:raise CommandError('新库迁移摘要不匹配，未切换')
                if target.get('sourceFrozenAt') != state.updated_at.isoformat():
                    raise CommandError('快照不属于本次冻结，须重新导出最终快照并迁移')
                state.revision=3
            state.save(update_fields=['revision','updated_at'])
        self.stdout.write(f'BOM owner state: {state.revision}')
