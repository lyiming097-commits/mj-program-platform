from ..inventory.models import InventorySnapshot, InventoryPolicy
from .common import SOURCE, decimal


def seed_stock(seed):
    for row in seed.fixture["records"]["inventory"]:
        ledger = seed.ledger("mj")
        item = seed.item(row)
        key = f"inventory:{row['code']}:{row['unit']}"
        seed.create(InventorySnapshot, key, ledger=ledger, item=item,
            source_app=SOURCE, warehouse_external_id=key, warehouse_name=row["warehouse"],
            source_revision=1, qualified_on_hand=decimal(row["stock"]["mj"]),
            reserved_quantity=decimal(row["occupied"]), pending_inspection_quantity=decimal(row["pending"]),
            as_of=seed.as_of)
        seed.create(InventoryPolicy, key, ledger=ledger, item=item,
            target_quantity=decimal(row["target"]) if row["hasTarget"] else None,
            replenishment_days=row["cycle"], daily_consumption=decimal(row["daily"]), default_supply=row["supply"])
    # The prototype's source-pool material stock is a separate stock view.
    for row in seed.fixture["prototype"]["sourcing"]["inventory"]:
        item = seed.item(row)
        for account, field in [("mj", "stockA"), ("baonuo", "stockB")]:
            key = f"material:{account}:{row['code']}:{row['unit']}"
            seed.create(InventorySnapshot, key, ledger=seed.ledger(account), item=item,
                source_app=SOURCE, warehouse_external_id="prototype-material-stock",
                warehouse_name="", source_revision=1, qualified_on_hand=decimal(row[field]),
                reserved_quantity=decimal(row["occupied"]) if account == "mj" else 0,
                pending_inspection_quantity=decimal(row["pendingInspection"]) if account == "mj" else 0,
                as_of=seed.as_of)
