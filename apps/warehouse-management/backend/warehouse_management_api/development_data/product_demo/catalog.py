"""Validate an authorized API snapshot without inventing product identities."""
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5

from ...application.errors import DomainError
from ...master_data.categories.models import MaterialCategory
from ...master_data.models import Material, Warehouse, WarehouseLocation


MARKER = 'warehouse-demo:product-archive:v1'
NOTE = MARKER + '｜模拟展示，非真实业务；数量、库存成本及往来方均为模拟值'
WAREHOUSES = (('DEMO-PA-MAIN', '模拟展示·产品仓'), ('DEMO-PA-TURN', '模拟展示·周转仓'))


def operation_key(label):
    return uuid5(NAMESPACE_URL, MARKER + ':' + label)


def catalog_rows(payload):
    if not isinstance(payload, list) or not 6 <= len(payload) <= 30:
        raise DomainError('请选择 6 至 30 个有编码、名称和单位的产品', code='INVALID_DEMO_CATALOG')
    rows, ids, codes = [], set(), set()
    for raw in payload:
        if not isinstance(raw, dict):
            raise DomainError('产品快照格式无效', code='INVALID_DEMO_CATALOG')
        row = {key: str(raw.get(key) or '').strip() for key in (
            'id', 'kingdeeCode', 'name', 'model', 'unit', 'category', 'revision',
        )}
        limits = {'id': 64, 'kingdeeCode': 128, 'name': 255, 'model': 500, 'unit': 32, 'category': 64, 'revision': 128}
        if any(len(row[key]) > limit for key, limit in limits.items()) or any(not row[key] for key in ('id', 'kingdeeCode', 'name', 'unit')):
            raise DomainError('产品 ID、编码、名称、规格或单位缺失／超长', code='INVALID_DEMO_CATALOG')
        if row['id'] in ids or row['kingdeeCode'] in codes:
            raise DomainError('产品 ID 或编码重复，不按名称猜测合并', code='INVALID_DEMO_CATALOG')
        if raw.get('deleted') or raw.get('lifecycle') == '淘汰产品':
            raise DomainError('不能使用已删除或淘汰产品', code='INVALID_DEMO_CATALOG')
        ids.add(row['id'])
        codes.add(row['kingdeeCode'])
        rows.append(row)
    return rows


def catalog_signature(rows):
    return sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def conflicts(rows, companies):
    issues = []
    for row in rows:
        material = Material.objects.filter(code=row['kingdeeCode']).first()
        if material and (material.status != '启用' or any(
            getattr(material, field) != row[key]
            for field, key in (('name', 'name'), ('unit', 'unit'), ('specification', 'model'))
        )):
            issues.append(f"物料 {row['kingdeeCode']} 与产品档案不一致或已停用；不会覆盖已有物料")
    for company in companies:
        if company.status != '启用':
            issues.append(f'公司 {company.name} 已停用')
        for code, name in WAREHOUSES:
            warehouse = Warehouse.objects.filter(company=company, code=code).first()
            if warehouse or Warehouse.objects.filter(company=company, name=name).exists():
                issues.append(f'{company.name} 的演示仓库标识已存在，但数据集未完整登记；请先核对，不自动补库存')
    return issues


def create_master(rows, company):
    category, _ = MaterialCategory.objects.get_or_create(code='DEMO-PA', defaults={'name': '产品档案演示（模拟）'})
    if category.name != '产品档案演示（模拟）' or category.status != '启用':
        raise DomainError('演示分类编码冲突或已停用', code='DEMO_CONFLICT')
    materials = []
    for row in rows:
        material, _ = Material.objects.get_or_create(code=row['kingdeeCode'], defaults={
            'name': row['name'], 'specification': row['model'], 'unit': row['unit'],
            'category': category.name, 'category_node': category,
            'creation_key': operation_key('material:' + row['id']),
            'creation_signature': catalog_signature([row]),
        })
        from ...acceptance.catalog_fixture import bind_fixture
        bind_fixture(material)
        materials.append(material)
    warehouses, locations = [], []
    for code, name in WAREHOUSES:
        warehouse = Warehouse.objects.create(company=company, code=code, name=name,
            warehouse_type='成品库', location_description=NOTE, manager_name='模拟展示', capacity='10000')
        warehouses.append(warehouse)
        locations.append([WarehouseLocation.objects.create(warehouse=warehouse, code=f'DEMO-{index:02}',
            zone='模拟展示区', category='产品存储', capacity='1000') for index in range(1, 4)])
    return materials, warehouses, locations
