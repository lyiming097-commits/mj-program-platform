from django.core.management.base import CommandError

from ...catalogs.models import Item, SupplierLedgerProfile
from ...shared.imports import import_snapshots
from ...supplier_relations import supply_services
from ...supplier_relations.supply_serializers import SupplyCreate
from ..rebuild.common import validated
from .common import DATASET, NOTE


def prepare(suite):
    # Use real outsourcing nodes from Product Archive; ordinary purchased
    # materials must never be relabelled as outsourcing just to fill a fixture.
    rows = [row for row in suite.source["rows"] if row["supplyType"] == "委外"]
    suite.materials = []
    for row in rows:
        item = Item.objects.filter(code=row["materialCode"], unit=row["unit"], enabled=True).first()
        if item and item not in suite.materials:
            suite.materials.append(item)
    if not suite.materials:
        raise CommandError("当前产品档案 BOM 没有已同步的有效委外物料，不能伪造委外材料")
    for index, name in enumerate(("贴皮油漆", "木作外协", "综合加工"), 1):
        supplier_id, profile_id = suite.identity(f"supplier:{index}"), suite.identity(f"profile:{index}")
        import_snapshots(suite.ctxs["manager"], [
            {"kind": "supplier", "key": str(supplier_id), "revision": 1, "payload": {
                "id": str(supplier_id), "code": f"DEV-OUT-S{index:02d}",
                "name": name + "供应商【委外场景】", "contactName": "模拟联系人",
                "address": "开发模拟地址，不用于实际发货", "contactPhone": "", "taxNumber": ""}},
            {"kind": "supplierProfile", "key": str(profile_id), "revision": 1, "payload": {
                "id": str(profile_id), "ledgerId": str(suite.ledger.pk), "supplierId": str(supplier_id),
                "cooperationStatus": "合作中", "settlementSnapshot": {"developmentDataset": DATASET}}},
        ], apply=True)
        profile = SupplierLedgerProfile.objects.get(pk=profile_id)
        suite.profiles.append(profile)
        supply_services.create(suite.ctxs["manager"], validated(SupplyCreate, {
            "operationId": str(suite.identity(f"supply:{index}")), "supplierId": str(supplier_id),
            "itemIds": [str(item.pk) for item in suite.materials], "kind": "outsource",
            "isPreferred": False, "note": NOTE,
        }))
