"""Add suppliers and dedicated resources without changing existing settings or grants."""
from ...catalogs.models import Supplier, SupplierLedgerProfile
from ...shared.imports import import_snapshots
from ...workshops.models import Workshop, WorkshopResource
from ...supplier_relations import supply_services
from ...supplier_relations.supply_serializers import SupplyCreate
from ..rebuild.common import validated
from .common import DATASET, NOTE, identity


def prepare(suite):
    manager = suite.ctxs["manager"]
    for index, name in enumerate(["电子元件", "钣金加工", "木作加工", "物流服务", "综合备选"], 1):
        supplier_id, profile_id = identity(f"supplier:{index}"), identity(f"profile:{index}")
        import_snapshots(manager, [
            {"kind": "supplier", "key": str(supplier_id), "revision": 1, "payload": {
                "id": str(supplier_id), "code": f"DEV-SC-S{index:02d}",
                "name": f"{name}供应商【开发场景】", "contactName": "开发模拟联系人",
                "address": "开发模拟地址，不用于实际收货", "taxNumber": "", "contactPhone": ""}},
            {"kind": "supplierProfile", "key": str(profile_id), "revision": 1, "payload": {
                "id": str(profile_id), "ledgerId": str(suite.ledger.pk), "supplierId": str(supplier_id),
                "cooperationStatus": "合作中", "settlementSnapshot": {"developmentDataset": DATASET}}},
        ], apply=True)
        profile = SupplierLedgerProfile.objects.get(pk=profile_id)
        suite.profiles.append(profile)
    # Dedicated assembly groups keep task-sheet ownership separate from manual work.
    for workshop in Workshop.objects.filter(ledger=suite.ledger, code="assembly"):
        for index in (1, 2):
            resource = WorkshopResource.objects.create(
                id=identity(f"resource:{workshop.code}:{index}"), ledger=suite.ledger,
                workshop=workshop, name=f"开发场景装配组{index}",
                staff=3,
                enabled=True, created_by_user_id=DATASET)
            suite.resources[(workshop.code, index)] = resource
    leaves = [r for r in suite.source["rows"] if r["sourceNodeId"] not in
              {p["parentSourceNodeId"] for p in suite.source["rows"]}]
    from ...catalogs.models import Item
    suite.materials = [Item.objects.get(code=r["materialCode"], unit=r["unit"], enabled=True)
                       for r in leaves if r["supplyType"] == "外购"][:6]
    for index, profile in enumerate(suite.profiles[:3]):
        supply_services.create(manager, validated(SupplyCreate, {
            "operationId": str(identity(f"supply:{index}")), "supplierId": str(profile.supplier_id),
            "itemIds": [str(item.pk) for item in suite.materials],
            "kind": "outsource" if index == 1 else "purchase", "isPreferred": False, "note": NOTE,
        }))
