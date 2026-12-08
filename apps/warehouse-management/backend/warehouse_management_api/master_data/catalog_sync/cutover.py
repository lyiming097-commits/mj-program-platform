"""Explicit, digest-bound initial reconciliation. Preview never creates lock/state rows."""
import json
from hashlib import sha256
from django.db import transaction
from django.utils import timezone
from ...application.errors import DomainError
from ..models import Material, MaterialCategory
from ..categories.numbering import lock_catalog
from .client import timestamp, validate_row, source_error
from .models import CatalogMaterialBinding, CatalogSyncState
from .writer import apply_rows, category_path, category_code, identity_references, source_values


def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()


def validate_snapshot(snapshot):
    if not isinstance(snapshot,dict) or snapshot.get('source') != 'product-archive' or snapshot.get('schemaVersion') != 1 or not isinstance(snapshot.get('items'),list) or not snapshot['items']:
        raise source_error('首次切换要求非空的完整产品档案快照')
    until = timestamp(snapshot.get('syncUntil'))
    if until > timezone.now():
        raise source_error('产品档案快照时间超出当前时间')
    ids,codes = set(),set()
    for row in snapshot['items']:
        ident,revision = validate_row(row)
        if ident in ids or row['materialCode'] in codes or revision > until:
            raise source_error('产品档案快照身份重复或时间无效')
        ids.add(ident); codes.add(row['materialCode'])
    return codes


def database_state():
    materials = list(Material.objects.order_by('pk').values())
    relations = {}
    for relation in Material._meta.related_objects:
        model = relation.related_model
        relations[model._meta.db_table+'.'+relation.field.name] = list(model.objects.order_by('pk').values_list('pk',relation.field.attname))
    return {'materials':materials,'categories':list(MaterialCategory.objects.order_by('pk').values()),
            'bindings':list(CatalogMaterialBinding.objects.order_by('pk').values()),
            'state':list(CatalogSyncState.objects.order_by('pk').values()),'references':relations}


def preview(snapshot):
    codes = validate_snapshot(snapshot)
    db = database_state()
    by_code = {row['code']:row for row in db['materials']}
    missing = [row for row in db['materials'] if row['code'] not in codes]
    protected = {}
    missing_ids = {row['id'] for row in missing}
    for key,values in db['references'].items():
        matches = [(pk,ident) for pk,ident in values if ident in missing_ids]
        if matches:
            protected[key] = matches
    referenced = identity_references(list(by_code_row['id'] for by_code_row in db['materials']))
    created,updated,conflicts = [],[],[]
    bindings = {int(row['source_material_id']):row for row in db['bindings']}
    owners = {row['material_id']:int(row['source_material_id']) for row in db['bindings'] if row['material_id']}
    for row in snapshot['items']:
        old = by_code.get(row['materialCode'])
        source_id = int(row['id'])
        binding = bindings.get(source_id)
        if old and owners.get(old['id'], source_id) != source_id:
            conflicts.append({'code':old['code'],'reason':'同码物料已经绑定其他来源 ID'})
        if binding and binding['material_id'] and (not old or binding['material_id'] != old['id']):
            conflicts.append({'code':row['materialCode'],'reason':'来源 ID 已绑定其他仓储物料'})
        if old is None:
            created.append({'sourceMaterialId':row['id'],'code':row['materialCode']})
            continue
        changes = {field:{'before':old[field],'after':value} for field,value in source_values(row,None).items()
                   if field != 'category_node_id' and old[field] != value}
        if changes:
            updated.append({'id':old['id'],'code':old['code'],'changes':changes})
        if old['id'] in referenced and old['unit'] != row['unit']:
            conflicts.append({'code':old['code'],'reason':'物料已被业务引用，单位不能自动改变'})
    if protected:
        conflicts.append({'reason':'待删除物料存在引用','references':protected})
    state = db['state']
    if state and state[0]['activated_at']:
        conflicts.append({'reason':'主档已经切换，请使用增量同步；首次切换命令不能重复删除'})
    report = {'source':'product-archive','sourceDigest':digest({'source':snapshot['source'],'items':sorted(snapshot['items'],key=lambda row:int(row['id']))}),'databaseDigest':digest(db),
        'sourceCount':len(snapshot['items']),'enabledCount':sum(not row['deleted'] for row in snapshot['items']),
        'disabledCount':sum(row['deleted'] for row in snapshot['items']),
        'created':created,'updated':updated,'deleted':missing,'conflicts':conflicts,
        'classification':'来源三级科目只读镜像','units':'来源原值，允许空单位'}
    report['expectedDigest'] = digest(report)
    return report


@transaction.atomic
def apply(snapshot, expected_digest):
    if not expected_digest:
        raise DomainError('正式切换必须提供预检摘要',code='CATALOG_DIGEST_REQUIRED')
    lock_catalog()
    list(Material.objects.select_for_update().order_by('pk').values_list('pk',flat=True))
    report = preview(snapshot)
    if report['expectedDigest'] != expected_digest:
        raise DomainError('来源快照或数据库状态已变化，请重新预检',code='CATALOG_DIGEST_CHANGED',status_code=409)
    if report['conflicts']:
        raise DomainError('物料切换存在冲突，整批未写入',code='CATALOG_CUTOVER_CONFLICT',status_code=409,details=report['conflicts'])
    ids = [row['id'] for row in report['deleted']]
    Material.objects.filter(pk__in=ids).delete()
    counts = apply_rows(snapshot['items'],strict=True)
    from ...inventory.models import InventoryBalance
    InventoryBalance.objects.filter(status='低于安全线').update(status='正常')
    # These are replaceable read projections, never business documents or ledger entries.
    from ...integrations.procurement.models import ProcurementReadSnapshot, ProcurementInventorySnapshot
    ProcurementReadSnapshot.objects.all().delete()
    ProcurementInventorySnapshot.objects.all().delete()
    from .projections import rebuild_catalog_facts
    fact_counts = rebuild_catalog_facts(ids)
    now = timezone.now()
    CatalogSyncState.objects.update_or_create(source='product-archive',defaults={
        'activated_at':now,'checkpoint':timestamp(snapshot['syncUntil']),'last_success_at':now,
        'last_full_at':now,'last_error':'','counts':counts,'mode':'','cursor':'','lease_owner':'','lease_until':None})
    return {**report,'applied':True,'appliedAt':now.isoformat(),'counts':counts,'rebuiltFacts':fact_counts}
