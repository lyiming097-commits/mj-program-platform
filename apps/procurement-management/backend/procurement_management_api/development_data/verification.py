"""Read-only acceptance audit of the procurement development dataset."""
from django.core.management.base import CommandError
from ..catalogs.models import Item, Ledger
from ..tasks.models import ProcurementTask
from ..prototype_seed.common import identity
from ..material_sync.models import MaterialSyncBinding
from ..warehouse_sync.models import WarehouseObjectBinding, WarehouseSyncBinding
from ..inventory.models import InventorySnapshot
from ..bom.product_archive_client import ProductArchiveClient
from ..org_client import get_auth_organization_snapshot


def verify(data):
    _, employees, _ = get_auth_organization_snapshot()
    available = {p["userId"] for p in employees}
    issues = [f"Auth 员工不可用：{p['name']}" for p in data["employees"] if p["id"] not in available]
    linked = total = 0
    for spec in data["tasks"]:
        task = ProcurementTask.objects.filter(pk=identity("procurementtask", spec["number"])).first()
        if not task:
            issues.append(f"任务缺失：{spec['number']}")
            continue
        for product in task.products.all():
            total += 1
            linked += bool(product.item_id and product.series_id)
    if total != linked:
        issues.append(f"任务明细关联不完整：{linked}/{total}")
    client, boms = ProductArchiveClient(), {}
    specs = data["products"]
    for start in range(0, len(specs), 30):
        snapshot = client.get_boms(kingdee_codes=[p["code"] for p in specs[start:start + 30]], fresh_only=True)
        boms.update({p["product"]["kingdeeCode"]: p.get("bom") for p in snapshot.payload["items"]})
    for spec in specs:
        if spec["bom"] and not boms.get(spec["code"]):
            issues.append(f"BOM 不可用：{spec['code']}")
    component_codes = {row['code'] for product in specs for row in product['bom']}
    conflicts = []
    for spec in data["materials"]:
        item = Item.objects.filter(code=spec["code"], unit=spec["unit"]).first()
        if spec['code'] in component_codes and (not item or not MaterialSyncBinding.objects.filter(item=item, status="ready").exists()):
            issues.append(f"材料同步不可用：{spec['code']}/{spec['unit']}")
        units = sorted(set(Item.objects.filter(code=spec['code']).values_list('unit', flat=True)))
        if len(units) > 1:
            conflicts.append({'code': spec['code'], 'units': units, 'usedInBom': spec['code'] in component_codes,
                              'resolution': '保留既有档案；自动同步阻断，未换算、合并或覆盖'})
    ledgers = list(Ledger.objects.filter(code__in=[r["code"] for r in data["ledgers"]]))
    for ledger in ledgers:
        count = WarehouseObjectBinding.objects.filter(ledger=ledger, kind="material").count()
        if ledger.subject_id.startswith("prototype:") or count < len(data["materials"]):
            issues.append(f"账套主体或仓储物料映射未完成：{ledger.code}/{count}")
        binding = WarehouseSyncBinding.objects.filter(ledger=ledger).first()
        expected = next(row['companyCode'] for row in data['ledgers'] if row['code'] == ledger.code)
        remote = next((row for row in data.get('warehouse', {}).get('bindings', []) if row['companyCode'] == expected), None)
        if not binding or (remote and binding.company_id != remote['companyId']):
            issues.append(f'仓储事实公司绑定未完成：{ledger.code}')
        current = InventorySnapshot.objects.filter(ledger=ledger, item__code__in=component_codes,
                                                   source_app='warehouse-management', is_current=True)
        if current.values('item_id').distinct().count() < len(component_codes):
            issues.append(f'账套材料库存事实未同步完整：{ledger.code}')
    result = {"taskLines": total, "linkedLines": linked, "productsWithBom": sum(bool(v) for v in boms.values()),
              "employees": len(data["employees"]), "ledgers": len(ledgers), "bomMaterials": len(component_codes),
              "preservedConflicts": conflicts, "issues": issues}
    if issues:
        raise CommandError("联调数据验收失败：" + "；".join(issues))
    return result
