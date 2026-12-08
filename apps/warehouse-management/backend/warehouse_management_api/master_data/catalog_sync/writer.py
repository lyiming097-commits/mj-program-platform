"""Transactional replica writes; all network reads happen before entering here."""
from collections import Counter
from hashlib import sha256
import json
import re
from django.db import transaction
from django.utils import timezone
from ...application.errors import DomainError
from ..models import Material, MaterialCategory
from ..categories.numbering import lock_catalog, reserve_code
from .client import validate_row
from .models import CatalogMaterialBinding

FIELDS = ('code','name','specification','unit','common_unit','category','category_node_id','status')


def identity_references(ids):
    """Operational identities, excluding this replica and company display defaults."""
    result = set()
    if not ids:
        return result
    for relation in Material._meta.related_objects:
        if relation.related_model._meta.model_name in ('catalogmaterialbinding','materialcompanyprofile','materialtreerelation'):
            continue
        result.update(relation.related_model.objects.filter(**{relation.field.attname+'__in':ids})
                      .values_list(relation.field.attname, flat=True).distinct())
    return result


def category_path(row):
    return tuple(row[key] for key in ('subjectLevelOne','subjectLevelTwo','subjectLevelThree') if row[key])


def category_code(path):
    return 'PA.'+'.'.join(sha256(json.dumps(path[:i],ensure_ascii=False).encode()).hexdigest()[:24] for i in range(1,len(path)+1))


def source_values(row, category_id):
    return dict(code=row['materialCode'], name=row['materialName'], specification=row['materialSpec'],
                unit=row['unit'], common_unit='', category=row['materialCategory'], category_node_id=category_id,
                status='停用' if row['deleted'] else '启用')


def sync_categories(rows):
    nodes = {node.code:node for node in MaterialCategory.objects.filter(code__startswith='PA.')}
    for row in rows:
        path = category_path(row)
        parent = None
        for depth in range(1,len(path)+1):
            code = category_code(path[:depth])
            node = nodes.get(code)
            if node is None:
                node = MaterialCategory.objects.create(code=code,name=path[depth-1],parent=parent,sort_order=0)
                nodes[code] = node
            elif node.name != path[depth-1] or node.parent_id != (parent.pk if parent else None):
                raise DomainError('来源分类路径与既有镜像冲突',code='CATALOG_CATEGORY_CONFLICT',status_code=409)
            parent = node
    return nodes


@transaction.atomic
def apply_rows(rows, *, strict=False):
    envelopes = [(row,*validate_row(row)) for row in rows]
    if len({x[1] for x in envelopes}) != len(rows) or len({x[0]['materialCode'] for x in envelopes}) != len(rows):
        raise DomainError('来源物料 ID 或编码重复',code='CATALOG_SOURCE_CONFLICT',status_code=409)
    lock_catalog()
    source_ids = [entry[1] for entry in envelopes]
    bindings = {b.pk:b for b in CatalogMaterialBinding.objects.select_for_update().filter(pk__in=source_ids)}
    query = Material.objects.filter(code__in=[row['materialCode'] for row in rows]) | Material.objects.filter(pk__in=[b.material_id for b in bindings.values() if b.material_id])
    materials = list(query.select_for_update())
    by_code, by_id = {m.code:m for m in materials}, {m.pk:m for m in materials}
    other_bindings = {b.material_id:b.pk for b in CatalogMaterialBinding.objects.filter(material_id__in=by_id)}
    referenced = identity_references(list(by_id))
    nodes = sync_categories(rows)
    now = timezone.now()
    new_materials, changed_materials, new_bindings, changed_bindings, pending_links = [],[],[],[],[]
    counts = Counter()
    for row, ident, revision in sorted(envelopes,key=lambda entry:entry[1]):
        binding = bindings.get(ident)
        if binding and revision < binding.observed_revision:
            counts['unchanged'] += 1
            continue
        if binding and binding.observed_revision == revision and binding.source_snapshot == row and binding.status in ('ready','disabled'):
            counts['unchanged'] += 1
            continue
        new_binding = binding is None
        binding = binding or CatalogMaterialBinding(source_material_id=ident)
        material = by_id.get(binding.material_id) if binding.material_id else by_code.get(row['materialCode'])
        problem = None
        if material and other_bindings.get(material.pk,ident) != ident:
            problem = ('MATERIAL_SOURCE_CONFLICT','同码物料已关联其他产品档案 ID，禁止自动合并')
        if material and material.code != row['materialCode'] and by_code.get(row['materialCode']) not in (None,material):
            problem = ('MATERIAL_CODE_CONFLICT','来源编码与其他仓储物料冲突')
        if material and material.pk in referenced and (material.code != row['materialCode'] or material.unit != row['unit']):
            problem = ('MATERIAL_IDENTITY_IN_USE','已有业务引用的物料编码或单位发生变化，请核对历史计量，禁止自动替换')
        if problem and strict:
            raise DomainError(problem[1],code=problem[0],status_code=409)
        binding.observed_revision, binding.source_snapshot, binding.synced_at = revision,row,now
        binding.error_code = binding.error_message = ''
        if problem:
            binding.status,binding.error_code,binding.error_message = 'blocked',*problem
            if row['deleted'] and material and other_bindings.get(material.pk,ident) == ident:
                material.status, material.updated_at = '停用', now
                changed_materials.append(material)
            counts['blocked'] += 1
        else:
            path = category_path(row)
            values = source_values(row,nodes[category_code(path)].pk if path else None)
            if material is None:
                material = Material(**values,created_at=now,updated_at=now)
                new_materials.append(material)
                by_code[material.code] = material
                counts['created'] += 1
            elif any(getattr(material,key) != value for key,value in values.items()):
                old_code = material.code
                for key,value in values.items():
                    setattr(material,key,value)
                material.updated_at = now
                changed_materials.append(material)
                by_code.pop(old_code,None); by_code[material.code] = material
                counts['updated'] += 1
            else:
                counts['unchanged'] += 1
            binding.status = 'disabled' if row['deleted'] else 'ready'
            binding.applied_revision = revision
            pending_links.append((binding,material))
        (new_bindings if new_binding else changed_bindings).append(binding)
    Material.objects.bulk_create(new_materials,batch_size=500)
    Material.objects.bulk_update(changed_materials,[*FIELDS,'updated_at'],batch_size=500)
    for binding,material in pending_links:
        binding.material_id = material.pk
    CatalogMaterialBinding.objects.bulk_create(new_bindings,batch_size=500)
    CatalogMaterialBinding.objects.bulk_update(changed_bindings,
        ['material','observed_revision','applied_revision','source_snapshot','status','error_code','error_message','synced_at'],batch_size=500)
    # Existing counter metadata is archival, but an imported number is never made available again.
    maxima = {}
    for row in rows:
        parent, separator, tail = row['materialCode'].rpartition('.')
        if separator and re.fullmatch(r'[0-9]+', tail):
            maxima[parent] = max(maxima.get(parent, 0), int(tail))
    for parent, value in maxima.items():
        reserve_code(f'{parent}.{value}')
    return {key:counts[key] for key in ('created','updated','unchanged','blocked')}
