"""Validated, atomic, one-time transfer into the independent BOM tables."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.core.management.color import no_style
from django.db import connection, transaction
from ..models import Material, Bom, BomNode, InitialCatalogImport, AppConfigurationRevision
from . import models

COLLECTIONS = {
    'products': models.ProductArchiveProduct, 'materials': models.ProductArchiveBaseBomMaterial,
    'groups': models.ProductArchiveBomGroup, 'permissions': models.ProductArchiveBomPermission,
    'boms': models.ProductArchiveStandardBom, 'nodes': models.ProductArchiveStandardBomNode,
    'combinations': models.ProductArchiveProductBomCombination,
    'combinationItems': models.ProductArchiveProductBomCombinationItem, 'history': models.ProductArchiveHistory,
}


def validate(payload):
    if not isinstance(payload, dict):
        raise CommandError('快照须为JSON对象')
    if payload.get('schema') != 'bom-module-transfer-v1':
        raise CommandError('快照格式不匹配')
    result = {}
    for key, model in COLLECTIONS.items():
        rows = payload.get(key)
        if not isinstance(rows, list):
            raise CommandError('快照集合缺失：'+key)
        fields = {field.attname:field for field in model._meta.concrete_fields}
        prepared, ids = [], set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), int) or isinstance(row['id'],bool) or row['id'] <= 0 or row['id'] in ids:
                raise CommandError(key+' 包含无效或重复编号')
            if set(row)-set(fields):
                raise CommandError(key+' 包含未知字段：'+','.join(sorted(set(row)-set(fields))))
            ids.add(row['id']); values={}
            for name, field in fields.items():
                if name not in row:
                    if field.has_default(): values[name]=field.get_default()
                    elif field.null: values[name]=None
                    elif field.blank and field.get_internal_type() in ('CharField','TextField'):values[name]=''
                    else:raise CommandError(key+' 缺少字段：'+name)
                    continue
                value=row[name]
                try:
                    if field.is_relation:
                        value=field.target_field.to_python(value)
                    else:
                        value=field.to_python(value)
                    field.run_validators(value)
                    if value is None and not field.null:raise ValidationError('不允许为空')
                    if isinstance(value,Decimal) and not value.is_finite():raise ValidationError('无效数值')
                except (ValidationError,ValueError,TypeError) as exc:
                    raise CommandError(f'{key} #{row["id"]} {name}: {exc}') from None
                values[name]=value
            prepared.append(model(**values))
        result[key]=prepared
    index={key:{row.pk:row for row in rows} for key,rows in result.items()}
    for key, rows in result.items():
        for row in rows:
            for field in row._meta.concrete_fields:
                if not field.is_relation:continue
                foreign=getattr(row,field.attname)
                if foreign is None:continue
                target=next((k for k,v in COLLECTIONS.items() if v==field.related_model),None)
                if target is None or foreign not in index[target]:raise CommandError(f'{key} #{row.pk} 引用不存在：{field.attname}')
    for row in result['nodes']:
        if row.quantity<=0:raise CommandError('节点数量须大于零')
        visited=set();current=row
        while current:
            if current.pk in visited or len(visited)>64:raise CommandError('BOM循环或层级过深')
            if current.bom_id!=row.bom_id:raise CommandError('BOM节点跨结构引用')
            visited.add(current.pk);current=index['nodes'].get(current.parent_id)
    for key,fields in [('materials',('material_code',)),('materials',('drawing_number',)),('boms',('product_id',)),('permissions',('key',)),('combinationItems',('combination_id','material_id')),('history',('code',))]:
        seen=set()
        for item in result[key]:
            value=tuple(getattr(item,f) for f in fields)
            if None in value:continue
            if value in seen:raise CommandError(key+' 唯一字段重复：'+','.join(fields))
            seen.add(value)
    revisions = payload.get('configurationRevisions', [])
    if not isinstance(revisions, list) or any(not isinstance(row, dict) or row.get('key') not in ('bom-groups', 'base-bom-maintenance') or type(row.get('revision')) is not int or row['revision'] < 1 for row in revisions):
        raise CommandError('BOM配置修订号无效')
    if len({row['key'] for row in revisions}) != len(revisions):
        raise CommandError('BOM配置修订号重复')
    if not isinstance(payload.get('administratorScopes', {}), dict):
        raise CommandError('原管理员权限快照无效')
    return result


def verify_rows(prepared):
    """Compare every source field, including IDs, relations, decimals and full timestamps."""
    verified = {}
    for key, model in COLLECTIONS.items():
        expected = {row.pk: row for row in prepared[key]}
        count = 0
        for actual in model.objects.iterator(chunk_size=500):
            row = expected.get(actual.pk)
            if row is None:
                raise CommandError(f'{key} 存在快照外记录 #{actual.pk}')
            for field in model._meta.concrete_fields:
                if getattr(row, field.attname) != getattr(actual, field.attname):
                    raise CommandError(f'{key} #{actual.pk} 字段核对失败：{field.attname}')
            count += 1
        if count != len(expected):
            raise CommandError(key + ' 记录数量不一致')
        verified[key] = count
    return verified


def legacy_guard():
    """Reject any later material/BOM edits before making the new schema authoritative."""
    if not Material.objects.exists() and not Bom.objects.exists():return {'empty':True}
    initial=InitialCatalogImport.objects.filter(pk=1).first()
    if not initial:raise CommandError('现有物料库没有初始复制凭证，须先对账，禁止覆盖')
    counts={'materials':Material.objects.count(),'boms':Bom.objects.count(),'nodes':BomNode.objects.count()}
    if any(counts[k]!=initial.counts.get(k) for k in counts) or Material.objects.filter(revision__gt=1).exists() or Bom.objects.filter(revision__gt=1).exists():
        raise CommandError('现有物料管理有初始复制后的新增或修改，须先生成逐条合并方案；未写入任何迁移数据')
    return {'initialDigest':initial.digest,'counts':counts}


def transfer(payload, digest, apply=False):
    prepared=validate(payload)
    counts={key:len(rows) for key,rows in prepared.items()}
    legacy=legacy_guard()
    state=models.BomMigrationState.objects.filter(pk=1).first()
    if state:
        if state.digest==digest:return {'alreadyImported':True,'sha256':digest,'counts':state.manifest['counts']}
        raise CommandError('迁移已经完成，禁止重复导入或覆盖新系统资料')
    report={'validated':True,'sha256':digest,'counts':counts,'legacy':legacy}
    if not apply:return report
    with transaction.atomic():
        # A singleton already present in every App database serializes imports and legacy writes.
        from ..models import CatalogSettings
        CatalogSettings.objects.select_for_update().get(pk=1)
        legacy_guard()
        if models.BomMigrationState.objects.exists() or any(model.objects.exists() for model in COLLECTIONS.values()):
            raise CommandError('迁移目标表非空，禁止覆盖')
        for key, model in COLLECTIONS.items():
            rows=prepared[key]
            # auto_now* replaces imported dates during bulk_create; restore exact source values afterwards.
            dates={row.pk:(row.created_at,row.updated_at) for row in rows}
            model.objects.bulk_create(rows,batch_size=500)
            for row in rows:row.created_at,row.updated_at=dates[row.pk]
            model.objects.bulk_update(rows,['created_at','updated_at'],batch_size=500)
        for row in payload.get('configurationRevisions',[]):
            AppConfigurationRevision.objects.update_or_create(key='bom:'+row['key'],defaults={'revision':row['revision']})
        if connection.vendor=='postgresql':
            with connection.cursor() as cursor:
                for sql in connection.ops.sequence_reset_sql(no_style(),list(COLLECTIONS.values())):cursor.execute(sql)
        models.BomMigrationState.objects.create(pk=1,digest=digest,manifest={**report,'exportedAt':payload.get('exportedAt'),
            'administratorScopes':payload.get('administratorScopes',{}),'sourceFrozenAt':payload.get('sourceFrozenAt')})
        actual={key:model.objects.count() for key,model in COLLECTIONS.items()}
        if actual!=counts:raise CommandError('迁移后数量核对失败，已回滚')
        verify_rows(prepared)
    return {**report,'imported':True}
