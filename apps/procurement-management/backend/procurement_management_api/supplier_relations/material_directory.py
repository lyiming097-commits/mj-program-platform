"""Material-group pagination restricted to the synchronized material archive."""
from collections import defaultdict
from uuid import UUID

from django.db.models import CharField, Count, F, OuterRef, Q, Subquery, Value
from django.db.models.functions import Cast, Coalesce

from .material_scope import archive_items
from .supply_queries import filter_reference_values, relations, relation_row


FIELDS = ("material_id", "material_code", "material_name", "material_model",
          "material_specification", "material_unit", "material_enabled", "association")


def group_key(row):
    return f"item:{UUID(row['material_id'])}"


def query(ctx, params):
    ctx.require_business()
    supplies = relations(ctx, {key: params[key] for key in ("kind", "enabled") if key in params})
    supplies = filter_reference_values(supplies, params)
    if params.get("supplier"):
        term = params["supplier"]
        supplies = supplies.filter(Q(supplier__name__icontains=term) | Q(supplier__code__icontains=term))
    catalog = archive_items().filter(default_supply__in=("buy", "outsource"))
    if params.get("association") == "pending":
        # Keep old URLs valid; unlinked source records are not archive materials.
        catalog = catalog.none()
    if params.get("supplier") or params.get("kind") or "enabled" in params or any(
            key in params for key in ("referencePriceMin", "referencePriceMax", "referencePriceDateFrom", "referencePriceDateTo")):
        catalog = catalog.filter(pk__in=supplies.values("item_id"))
    for key, field in [("itemCode", "code"), ("itemName", "name"), ("unit", "unit")]:
        if params.get(key):
            catalog = catalog.filter(**{f"{field}__icontains": params[key]})
    if params.get("unitExact"):
        catalog = catalog.filter(unit=params["unitExact"])
    if params.get("model"):
        term = params["model"]
        catalog = catalog.filter(Q(model__icontains=term) | Q(specification__icontains=term))
    association = params.get("association")
    if association in {"active", "inactive"}:
        catalog = catalog.filter(enabled=association == "active")
    if params.get("q"):
        term = params["q"]
        catalog = catalog.filter(Q(code__icontains=term) | Q(name__icontains=term) |
                                 Q(model__icontains=term) | Q(specification__icontains=term))
    count_bounds = {f"filtered_supplier_count__{lookup}": params[key] for key, lookup in
                    [("supplierCountMin", "gte"), ("supplierCountMax", "lte")] if key in params}
    if count_bounds:
        counts = supplies.filter(item_id=OuterRef("pk")).order_by().values("item_id").annotate(
            total=Count("supplier_id", distinct=True)).values("total")
        catalog = catalog.alias(filtered_supplier_count=Coalesce(Subquery(counts), 0)).filter(**count_bounds)
    catalog = catalog.order_by().annotate(
        material_id=Cast("pk", CharField()), material_code=F("code"), material_name=F("name"),
        material_model=F("model"), material_specification=F("specification"), material_unit=F("unit"),
        material_enabled=F("enabled"), association=Value("linked", output_field=CharField()),
    ).values(*FIELDS)
    return catalog.order_by("material_code", "material_unit", "material_name", "material_model", "material_id"), supplies


def prepare_page(rows, supplies):
    """One relationship query for a material page, including all child rows."""
    grouped = defaultdict(list)
    if rows:
        for supply in supplies.filter(item_id__in=[row["material_id"] for row in rows]).order_by("supplier__name", "supplier_id", "kind", "pk"):
            grouped[f"item:{supply.item_id}"].append(relation_row(supply))
    for row in rows:
        row["supplies"] = grouped[group_key(row)]


def material_row(row):
    children = row["supplies"]
    return {"id": group_key(row), "itemId": str(UUID(row["material_id"])),
            "itemCode": row["material_code"], "itemName": row["material_name"],
            "model": row["material_model"], "specification": row["material_specification"],
            "unit": row["material_unit"], "itemEnabled": row["material_enabled"],
            "association": row["association"], "supplierCount": len({r["supplierId"] for r in children}),
            "enabledSupplierCount": len({r["supplierId"] for r in children if r["enabled"]}), "supplies": children}
