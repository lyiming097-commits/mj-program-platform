from ..catalogs.models import Ledger, Item
from ..shared.services import find
from ..shared.errors import require
from .models import InventorySnapshot


def import_inventory(ctx, data, revision):
    ledger, item = find(Ledger, data["ledgerId"]), find(Item, data["itemId"])
    Ledger.objects.select_for_update(no_key=True).get(pk=ledger.pk)
    current = InventorySnapshot.objects.filter(
        ledger=ledger,
        item=item,
        source_app=data["sourceApp"],
        warehouse_external_id=data["warehouseExternalId"],
        is_current=True,
    ).first()
    require(
        not current or data["asOf"] >= current.as_of,
        "较新版本不能携带更早的库存时间",
        status=409,
    )
    InventorySnapshot.objects.filter(
        ledger=ledger,
        item=item,
        source_app=data["sourceApp"],
        warehouse_external_id=data["warehouseExternalId"],
        is_current=True,
    ).update(is_current=False)
    return InventorySnapshot.objects.create(
        ledger=ledger,
        item=item,
        source_app=data["sourceApp"],
        warehouse_external_id=data["warehouseExternalId"],
        warehouse_name=data["warehouseName"],
        source_revision=revision,
        qualified_on_hand=data["qualifiedOnHand"],
        reserved_quantity=data["reservedQuantity"],
        pending_inspection_quantity=data["pendingInspectionQuantity"],
        as_of=data["asOf"],
        created_by_user_id=ctx.user_id,
    )
