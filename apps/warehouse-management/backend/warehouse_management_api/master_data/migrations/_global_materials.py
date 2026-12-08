"""Frozen merge policy shared by the read-only preflight and data migration."""
import hashlib
import json
from collections import defaultdict, deque

from django.db import models


def material_fields(model):
    return [field for field in model._meta.fields
            if getattr(getattr(field, 'remote_field', None), 'model', None) is not None
            and field.remote_field.model._meta.label_lower == 'warehouse_master_data.material']


def plan_merge(registry, alias='default'):
    Material = registry.get_model('warehouse_master_data', 'Material')
    legacy = any(field.name == 'company' for field in Material._meta.fields)
    materials = list(Material.objects.using(alias).order_by('created_at', 'pk'))
    report = {'schema': 'company-materials' if legacy else 'global-materials',
              'materialCount': len(materials), 'emptyCodeIds': [], 'duplicateCodeGroups': [],
              'defaultWarehouses': [], 'materialReferences': [], 'blockingIssues': [],
              'mergeMap': {}, 'redundantTreeRelationIds': [], 'inventoryFactsWillBeReposted': False}
    if not legacy:
        from warehouse_management_api.companies.integrity import relationship_errors, balance_errors
        report['blockingIssues'].extend(relationship_errors(registry, alias) + balance_errors(registry, alias))
        return report
    Company = registry.get_model('warehouse_companies', 'WarehouseCompany')
    preferred = Company.objects.using(alias).filter(code='mj').values_list('pk', flat=True).first()
    Warehouse = registry.get_model('warehouse_master_data', 'Warehouse')
    warehouses = dict(Warehouse.objects.using(alias).values_list('pk', 'company_id'))
    groups = defaultdict(list)
    for row in materials:
        # Blank legacy codes are separate identities, never a merge group.
        groups[('code', row.code) if row.code.strip() else ('id', row.pk)].append(row)
        if not row.code.strip():
            report['emptyCodeIds'].append(row.pk)
    canonical = {}
    original_companies = {row.pk: row.company_id for row in materials}
    for rows in groups.values():
        primary = min(rows, key=lambda row: (row.company_id != preferred if preferred else False, row.created_at, row.pk))
        for row in rows:
            canonical[row.pk] = primary.pk
            report['defaultWarehouses'].append({'companyId': row.company_id, 'materialId': row.pk,
                'globalMaterialId': primary.pk, 'warehouseId': row.default_warehouse_id})
            if row.default_warehouse_id and warehouses.get(row.default_warehouse_id) != row.company_id:
                report['blockingIssues'].append(f'Material#{row.pk}: 默认仓库不属于原公司')
        if len(rows) > 1:
            report['duplicateCodeGroups'].append({'code': primary.code, 'ids': [row.pk for row in rows],
                'companyIds': [row.company_id for row in rows], 'units': sorted({row.unit for row in rows}),
                'primaryId': primary.pk, 'primaryRule': 'mj' if primary.company_id == preferred else 'earliest-created'})
            if len({row.unit for row in rows}) > 1:
                report['blockingIssues'].append(f'{primary.code}: 基本单位不一致，暂停自动合并')
    report['mergeMap'] = canonical

    Relation = registry.get_model('warehouse_master_data', 'MaterialTreeRelation')
    pairs = {}
    graph = defaultdict(set)
    for ident, parent, component in Relation.objects.using(alias).order_by('pk').values_list('pk', 'parent_material_id', 'component_material_id'):
        pair = (canonical[parent], canonical[component])
        if pair[0] == pair[1]:
            report['blockingIssues'].append(f'MaterialTreeRelation#{ident}: 合并后形成自引用')
        if pair in pairs:
            report['redundantTreeRelationIds'].append(ident)
        else:
            pairs[pair] = ident
            graph[pair[0]].add(pair[1])
    indegree = {ident: 0 for ident in set(canonical.values())}
    for targets in graph.values():
        for target in targets:
            indegree[target] += 1
    ready = deque(ident for ident, count in indegree.items() if count == 0)
    visited = 0
    while ready:
        node = ready.popleft()
        visited += 1
        for target in graph[node]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if visited != len(indegree):
        report['blockingIssues'].append('物料目录合并后形成循环：' + ','.join(str(i) for i, n in indegree.items() if n))

    for model in registry.get_models():
        fields = material_fields(model)
        for field in fields:
            report['materialReferences'].append({'model': model._meta.label, 'field': field.name,
                'rows': model.objects.using(alias).exclude(**{field.attname: None}).count(),
                'remappedRows': model.objects.using(alias).filter(**{field.attname + '__in': [k for k, v in canonical.items() if k != v]}).count()})
        if model is Relation or not fields:
            continue
        names = {field.name for field in fields}
        uniques = [tuple(fields) for fields in model._meta.unique_together]
        uniques += [tuple(c.fields) for c in model._meta.constraints
                    if isinstance(c, models.UniqueConstraint) and c.fields and c.condition is None]
        uniques += [(field.name,) for field in fields if field.unique]
        for columns in uniques:
            if not names.intersection(columns):
                continue
            seen = {}
            for row in model.objects.using(alias).values('pk', *columns).iterator(chunk_size=1000):
                key = tuple(canonical.get(row[column], row[column]) if column in names else row[column] for column in columns)
                if model._meta.model_name == 'inventorylot' and columns == ('material', 'batch_no'):
                    # The preceding lot migration replaces this legacy constraint
                    # with (company, material, batch_no), backfilled from the old material.
                    key = (original_companies[row['material']], *key)
                if None in key:
                    continue
                if key in seen:
                    report['blockingIssues'].append(f'{model.__name__}#{row["pk"]}/#{seen[key]}: 合并后唯一约束冲突 {columns}')
                seen[key] = row['pk']
    TransferLine = registry.get_model('warehouse_operations', 'TransferOrderLine')
    for row in TransferLine.objects.using(alias).values('pk', 'material_id', 'to_material_id'):
        if canonical.get(row['material_id']) != canonical.get(row['to_material_id']):
            report['blockingIssues'].append(f'TransferOrderLine#{row["pk"]}: 调出/调入物料编码不同，不能自动映射全局物料')
    from warehouse_management_api.companies.integrity import relationship_errors, balance_errors
    report['blockingIssues'].extend(relationship_errors(registry, alias) + balance_errors(registry, alias))
    return report


def fact_snapshot(registry, alias):
    """Keep IDs, business values, timestamps, events and ledger facts byte-stable."""
    snapshot = {}
    for model in registry.get_models():
        if not model._meta.app_label.startswith('warehouse_') or model._meta.model_name in (
                'material', 'materialcompanyprofile', 'materialtreerelation'):
            continue
        excluded = {field.attname for field in material_fields(model)}
        if model._meta.model_name == 'barcodelabel':
            excluded.add('target_id')
        fields = [field.attname for field in model._meta.fields if field.attname not in excluded]
        rows = list(model.objects.using(alias).order_by('pk').values(*fields))
        snapshot[model._meta.label] = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()
    return snapshot


def apply_merge(registry, schema_editor):
    alias = schema_editor.connection.alias
    if schema_editor.connection.vendor == 'postgresql':
        tables = sorted({model._meta.db_table for model in registry.get_models()
                         if model._meta.app_label.startswith('warehouse_') and model._meta.managed})
        with schema_editor.connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '10s'")
            cursor.execute('LOCK TABLE ' + ', '.join(schema_editor.quote_name(table) for table in tables) + ' IN EXCLUSIVE MODE')
    report = plan_merge(registry, alias)
    if report['blockingIssues']:
        raise RuntimeError('全局物料迁移预检失败：' + '；'.join(report['blockingIssues'][:100]))
    before = fact_snapshot(registry, alias)
    Material = registry.get_model('warehouse_master_data', 'Material')
    Profile = registry.get_model('warehouse_master_data', 'MaterialCompanyProfile')
    Relation = registry.get_model('warehouse_master_data', 'MaterialTreeRelation')
    Label = registry.get_model('warehouse_master_data', 'BarcodeLabel')
    canonical = report['mergeMap']
    # Delete redundant edges first so canonicalizing cannot hit the edge constraint.
    Relation.objects.using(alias).filter(pk__in=report['redundantTreeRelationIds']).delete()
    for row in report['defaultWarehouses']:
        Profile.objects.using(alias).get_or_create(company_id=row['companyId'], material_id=row['materialId'],
            defaults={'default_warehouse_id': row['warehouseId']})
    Material.objects.using(alias).filter(pk__in=report['emptyCodeIds']).update(code='')
    for duplicate, primary in canonical.items():
        if duplicate == primary:
            continue
        for model in registry.get_models():
            for field in material_fields(model):
                model.objects.using(alias).filter(**{field.attname: duplicate}).update(**{field.attname: primary})
        Label.objects.using(alias).filter(target_type='material', target_id=str(duplicate)).update(target_id=str(primary))
        Material.objects.using(alias).filter(pk=duplicate).delete()
    if before != fact_snapshot(registry, alias):
        raise RuntimeError('全局物料迁移失败：非物料关联的历史业务事实发生变化，事务已回滚')
    if schema_editor.connection.vendor == 'postgresql':
        # Flush deferred FK triggers before the following schema operations.
        with schema_editor.connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
