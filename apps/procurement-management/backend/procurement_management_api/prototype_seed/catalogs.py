import re

from ..catalogs.models import CatalogProduct, Ledger, ProductSeries
from .common import SOURCE, person


def seed_catalogs(seed):
    outer = seed.fixture["prototype"]["sourcing"]
    for row in outer["accounts"]:
        seed.ledgers[row["id"]] = seed.create(
            Ledger, row["id"], code=row["code"], name=row["name"],
            subject_id=f"prototype:subject:{row['id']}",
            subject_snapshot={"source": SOURCE, "prototype": row},
            enabled=row["status"] == "启用",
        )
    library = outer["productLibrary"]
    for row in library["series"]:
        seed.series[row["id"]] = seed.create(
            ProductSeries, row["id"], code=row["id"], name=row["name"],
            default_purchaser_user_id=person(row["owner"]),
        )
    for row in library["products"]:
        series = seed.series[row["seriesId"]]
        product = seed.create(CatalogProduct, row["id"], name=row["name"], series=series)
        for variant in row["variants"]:
            seed.item({**variant, "name": row["name"], "category": "自制"}, kind="finished", series=series, product=product)
    # Stock and historical document names may differ for the same code/unit.
    # The catalog is canonical; each transaction keeps its original line snapshot.
    for row in seed.fixture["records"]["inventory"]:
        seed.item(row, kind={"成品": "finished", "半成品": "semi_finished"}.get(row["category"], "material"))
    for category, rows in seed.fixture["productCatalog"]["items"].items():
        for row in rows:
            match = re.match(r"[\d.]+\s+(.+)", row.get("quantity", ""))
            if match:
                seed.item({**row, "unit": match[1]}, kind={"finished": "finished", "module": "semi_finished"}.get(category, "material"))
    for row in seed.fixture["records"]["tasks"]:
        seed.profile(seed.ledger(row["accountId"]), row.get("supplier"))
        for product in row["products"]:
            seed.item(product, kind="finished")
            for material in product.get("bom", []):
                seed.item(material)
                seed.supplier(material.get("supplier"))
    for row in seed.fixture["records"]["purchases"]:
        seed.item(row)
        seed.profile(seed.ledger(row["accountId"]), row.get("supplier"))
    for row in seed.fixture["prototype"]["inventoryItems"]:
        seed.supplier(row.get("supplier"))
