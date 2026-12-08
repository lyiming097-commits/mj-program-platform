from django.db.models import Case, F, Q, When

from ..catalogs.models import Item, Ledger, Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrderLine
from ..settings.policy import supplier_eligible
from ..settings.resolver import effective_data
from ..shared.errors import require
from .queries import supplier_profiles
from .supply_models import SupplierSupply


def suppliers(ctx, term=""):
    ctx.require_business()
    rows = Supplier.objects.all()
    if not ctx.can_use_business:
        rows = rows.filter(pk__in=supplier_profiles(ctx).values("supplier_id"))
    if term:
        from .company_scope import supplier_search
        rows = rows.filter(supplier_search(term)).distinct()
    return rows.order_by("name", "code", "pk")


def supplier_row(row):
    return {"id": str(row.pk), "supplierId": str(row.pk), "code": row.code, "name": row.name,
            "contactName": row.contact_name, "contactPhone": row.contact_phone,
            "companySubjectId": row.company_subject_id, "companyName": row.company_name,
            "regionPrefix": row.region_prefix, "directoryDisabled": row.directory_disabled, "version": str(row.row_version)}


def filter_reference_values(rows, params):
    # All bounds apply to the same relationship, including zero-price boundaries.
    for key, lookup in [("referencePriceMin", "reference_price__gte"),
                        ("referencePriceMax", "reference_price__lte"),
                        ("referencePriceDateFrom", "reference_price_date__gte"),
                        ("referencePriceDateTo", "reference_price_date__lte")]:
        if key in params:
            rows = rows.filter(**{lookup: params[key]})
    return rows


def relations(ctx, params):
    rows = SupplierSupply.objects.select_related("item", "supplier").filter(supplier__in=suppliers(ctx)).annotate(
        **{f"display_{name}": Case(When(item__isnull=False, then=F(f"item__{field}")), default=F(source))
           for name, field, source in [("code", "code", "source_item_code"), ("name", "name", "source_item_name"), ("model", "model", "source_model"), ("unit", "unit", "source_unit")]}
    )
    if params.get("association"):
        rows = rows.filter(item__isnull=params["association"] == "pending")
    for key, field in [("supplierId", "supplier_id"), ("kind", "kind"), ("enabled", "enabled"), ("isPreferred", "is_preferred"), ("source", "source")]:
        if key in params:
            rows = rows.filter(**{field: params[key]})
    for key, field in [("itemCode", "display_code"), ("itemName", "display_name"), ("model", "display_model"), ("unit", "display_unit")]:
        if params.get(key):
            rows = rows.filter(**{f"{field}__icontains": params[key]})
    if params.get("unitExact"):
        rows = rows.filter(display_unit=params["unitExact"])
    if params.get("note"):
        rows = rows.filter(note__icontains=params["note"])
    if params.get("q"):
        term = params["q"]
        rows = rows.filter(Q(display_code__icontains=term) | Q(display_name__icontains=term) | Q(display_model__icontains=term))
    return filter_reference_values(rows, params).order_by("display_code", "display_unit", "kind", "pk")


def relation_row(row, *, include_source=False):
    item = row.item
    result = {"id": str(row.pk), "supplierId": str(row.supplier_id), "supplierName": row.supplier.name,
              "itemId": str(row.item_id) if row.item_id else None,
              "itemCode": item.code if item else row.source_item_code,
              "itemName": item.name if item else row.source_item_name,
              "model": item.model if item else row.source_model,
              "specification": item.specification if item else "", "unit": item.unit if item else row.source_unit,
              "itemEnabled": bool(item and item.enabled), "association": "linked" if item else "pending",
              "kind": row.kind, "enabled": row.enabled, "isPreferred": row.is_preferred,
              "note": row.note, "source": row.source, "version": str(row.row_version),
              "referencePrice": str(row.reference_price) if row.reference_price is not None else None,
              "referencePriceDate": row.reference_price_date.isoformat() if row.reference_price_date else None,
              "referenceCurrency": "CNY", "referencePriceSource": row.reference_price_source,
              "referencePriceStatus": "available" if row.reference_price is not None else "conflict" if row.reference_price_conflict else "empty",
              "importBatchId": str(row.import_batch_id) if row.import_batch_id else None,
              "sourceFileName": row.source_snapshot.get("fileName", "")}
    if include_source:
        result["sourceIdentity"] = {"code": row.source_item_code, "name": row.source_item_name, "model": row.source_model, "unit": row.source_unit}
        result["sourceEvidence"] = row.source_snapshot
    return result


def resolve(ctx, data):
    ctx.require_business()
    require(Ledger.objects.filter(pk=data["ledgerId"], enabled=True).exists(), "请选择有效的采购账套")
    settings = effective_data(data["ledgerId"])
    from .company_scope import eligible_profiles
    profiles = [row for row in eligible_profiles(data["ledgerId"]).select_related("supplier") if supplier_eligible(row, settings)]
    profiles_by_supplier = {row.supplier_id: row for row in profiles}
    ids = {row["itemId"] for row in data["items"] if row.get("itemId")}
    codes = {row.get("itemCode", "") for row in data["items"] if not row.get("itemId")}
    items = list(Item.objects.filter(Q(pk__in=ids) | Q(code__in=codes), enabled=True))
    by_id = {row.pk: row for row in items}
    by_code = {(row.code, row.unit): row for row in items}
    grouped = {}
    for relation in SupplierSupply.objects.filter(item__in=items, kind=data["kind"], enabled=True, supplier_id__in=profiles_by_supplier).filter(Q(source_unit="") | Q(source_unit=F("item__unit"))).select_related("supplier"):
        grouped.setdefault(relation.item_id, []).append(relation)
    # Shared reference prices take priority; actual history remains ledger-specific. Neither chooses a supplier.
    prices = {}
    history = PurchaseOrderLine.objects.filter(order__ledger_id=data["ledgerId"], order__kind=data["kind"], order__status="ordered", order__supplier_profile__in=profiles).select_related("order").order_by(F("order__ordered_at").desc(nulls_last=True), "-order__created_at", "-created_at")
    for line in history.filter(Q(item_id__in=by_id) | Q(item_code__in=codes | {row.code for row in items})):
        item = by_id.get(line.item_id) if line.item_id else by_code.get((line.item_code, line.unit))
        if item:
            prices.setdefault((item.pk, line.order.supplier_profile_id), str(line.unit_price))
    result = []
    for entry in data["items"]:
        item = by_id.get(entry.get("itemId")) if entry.get("itemId") else by_code.get((entry.get("itemCode", ""), entry.get("unit", "")))
        if item and entry.get('unit') is not None and item.unit != entry['unit']:
            item = None
        candidates = []
        for relation in grouped.get(item.pk if item else None, []):
            profile = profiles_by_supplier[relation.supplier_id]
            historical_price = prices.get((item.pk, profile.pk))
            shared_price = str(relation.reference_price) if relation.reference_price is not None else None
            candidates.append({"supplierId": str(relation.supplier_id), "supplierProfileId": str(profile.pk), "name": relation.supplier.name,
                               "isPreferred": relation.is_preferred, "unitPrice": shared_price if shared_price is not None else historical_price,
                               "priceSource": "shared_reference" if shared_price is not None else "ledger_history" if historical_price is not None else "",
                               "referencePriceDate": relation.reference_price_date.isoformat() if relation.reference_price_date else None,
                               "referenceCurrency": "CNY"})
        candidates.sort(key=lambda row: (not row["isPreferred"], row["name"], row["supplierId"]))
        preferred = next((row for row in candidates if row["isPreferred"]), None)
        recommended = preferred or (candidates[0] if len(candidates) == 1 else None)
        reason = "item_unmatched" if not item else "preferred" if preferred else "single" if recommended else "multiple" if candidates else "none"
        result.append({"key": entry["key"], "itemId": str(item.pk) if item else None, "candidates": candidates,
                       "recommendedSupplierProfileId": recommended["supplierProfileId"] if recommended else "", "reason": reason})
    return {"items": result, "suppliers": [{"value": str(row.pk), "label": row.supplier.name} for row in profiles]}
