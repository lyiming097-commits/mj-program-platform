"""Import explicit material mappings after live Warehouse API verification."""
from ..catalogs.models import Item, Ledger
from ..warehouse_sync.client import WarehouseClient
from ..warehouse_sync.mappings import import_bindings, remote_bindings


def prepare_bindings(data, *, apply=False):
    expected = {r["code"]: r["unit"] for r in data["materials"]}
    rows, client = [], WarehouseClient()
    for ledger in Ledger.objects.filter(code__in=[r["code"] for r in data["ledgers"]]):
        remote, _ = remote_bindings(client, ledger.pk)
        for entry in remote:
            source = entry["payload"]
            if source.get("type") != "material" or source.get("code") not in expected:
                continue
            item = Item.objects.get(code=source["code"], unit=expected[source["code"]])
            rows.append({"ledgerId": str(ledger.pk), "companyId": str(source["companyId"]), "kind": "material",
                "externalId": str(source["materialId"]), "targetId": str(item.pk), "unit": item.unit})
    result = import_bindings(rows, apply=apply, client=client)
    return {"applied": apply, "materialMappings": len(result["items"])}
