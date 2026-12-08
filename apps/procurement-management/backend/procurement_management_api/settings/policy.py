"""Business policy consumers, independent of settings editors and HTTP."""
from copy import deepcopy

from ..catalogs.models import SupplierLedgerProfile
from ..shared.errors import require
from .resolver import effective_data
from ..shared.business_definitions import BUSINESS_OPTIONS, ORDER_TEMPLATES


def options_at(data, path):
    if path.startswith("options.") and path.split(".")[1] in BUSINESS_OPTIONS:
        return deepcopy(BUSINESS_OPTIONS[path.split(".")[1]])
    for part in path.split("."):
        data = data[part]
    return data


def option_value(ledger_id, path, value, *, previous=None, allow_blank=True):
    value = str(value or "").strip()
    if value == previous or (allow_blank and not value):
        return value
    rows = options_at({}, path) if path.startswith("options.") and path.split(".")[1] in BUSINESS_OPTIONS else options_at(effective_data(ledger_id), path)
    matches = [row for row in rows if row.get("enabled", True) and value in (row["id"], row["label"])]
    require(len(matches) == 1, f"{value or path} 不是有效的采购选项", code="SETTINGS_OPTION_INVALID")
    return matches[0]["label"]


def demand_defaults(ctx, doc, data):
    for key, field, path in [("demandType", "demand_type", "options.demandTypes"),
                             ("materialType", "material_type", "options.materialTypes")]:
        if key in data:
            data[key] = option_value(doc.ledger_id, path, data[key], previous=getattr(doc, field, None))
    if "detailMode" not in data:
        data["detailMode"] = doc.detail_mode if not doc._state.adding else "remark"
    templates = ORDER_TEMPLATES
    key = data.get("detailTemplateKey") or (doc.detail_template_key if not doc._state.adding else next((row["id"] for row in templates if row["enabled"]), ""))
    if not doc._state.adding and key == doc.detail_template_key:
        return data
    template = next((row for row in templates if row["id"] == key and row["enabled"]), None)
    require(template is not None, "采购明细模板不存在或已停用", code="TEMPLATE_UNAVAILABLE")
    data["detailTemplateKey"] = key
    doc.detail_template_snapshot = deepcopy(template)
    return data


def supplier_eligible(profile, settings):
    if not settings["supplier"]["matching"]["requireActiveSupplier"]:
        return True
    active = next((row for row in settings["supplier"]["statuses"] if row["id"] == "supplier-status-1"), None)
    return bool(active and active["enabled"] and profile.cooperation_status_key == active["id"])


def require_supplier(ledger_id, supplier_id):
    profile = SupplierLedgerProfile.objects.select_related("supplier").filter(supplier_id=supplier_id).first()
    require(profile is not None, "供应商尚未建立共享合作档案", code="SUPPLIER_PROFILE_REQUIRED")
    from ..supplier_relations.company_scope import require_company
    require_company(profile.supplier, ledger_id)
    require(supplier_eligible(profile, effective_data()), "供应商未启用合作", code="SUPPLIER_INACTIVE")
    return profile


def match_supplier(ledger_id, *, code="", name="", tax_number=""):
    settings = effective_data(ledger_id)
    from ..supplier_relations.company_scope import eligible_profiles
    query = eligible_profiles(ledger_id).select_related("supplier")
    eligible = {row.supplier_id: row for row in query if supplier_eligible(row, settings)}
    hits = []
    for switch, field, value in [("matchByCode", "code", code), ("matchByName", "name", name), ("matchByTaxNumber", "tax_number", tax_number)]:
        value = str(value or "").strip().casefold()
        if settings["supplier"]["matching"][switch] and value:
            matches = {pk for pk, row in eligible.items()
                       if str(getattr(row.supplier, field) or "").strip().casefold() == value}
            if not matches and field == "code":
                from ..supplier_relations.directory_models import SupplierDirectorySource
                matches = set(SupplierDirectorySource.objects.filter(
                    supplier_id__in=eligible, original_code__iexact=value).values_list("supplier_id", flat=True))
            hits.append(matches)
    union = set().union(*hits) if hits else set()
    status = "unmatched" if not hits or any(not hit for hit in hits) else "matched" if len(union) == 1 else "ambiguous"
    if any(len(hit) > 1 for hit in hits) or len(union) > 1:
        status = "ambiguous"
    return {"matchStatus": status, "items": [
        {"id": str(row.supplier_id), "profileId": str(row.pk), "name": row.supplier.name,
         "code": row.supplier.code, "taxNumber": row.supplier.tax_number}
        for pk, row in eligible.items() if pk in union
    ]}


def match_invoice(data):
    if data.get("issuerSupplierId"):
        require_supplier(data["ledgerId"], data["issuerSupplierId"])
    else:
        result = match_supplier(data["ledgerId"], name=data.get("issuerName"), tax_number=data.get("issuerTaxNumber"))
        require(result["matchStatus"] != "ambiguous", "供应商匹配存在歧义或字段命中不同供应商，请手动选择开票供应商", code="SUPPLIER_MATCH_AMBIGUOUS")
        if result["matchStatus"] == "matched":
            data["issuerSupplierId"] = result["items"][0]["id"]
    return data
