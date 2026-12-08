"""Plan first, then apply the same supplier directory changes in one transaction."""
from collections import Counter, defaultdict
from copy import deepcopy
import re
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.utils import timezone

from ..audit.models import BusinessAction
from ..catalogs.models import Ledger, Supplier, SupplierLedgerProfile
from ..models import AppConfigurationRevision
from ..purchases.models import PurchaseOrder
from ..shared.errors import require
from ..shared.services import signature
from ..settings.resolver import effective_data
from .company_scope import DIRECTORY_KEY, PENDING, lock_directory
from .directory_models import SupplierDirectoryBatch, SupplierDirectorySource, SupplierRegion
from .directory_workbooks import ENTITY, SOURCES, classify, identity, source_summary
from .import_models import SupplierImportRecord

FIELDS = ("code", "company_subject_id", "company_name", "region_prefix", "directory_disabled",
          "contact_name", "contact_phone", "address", "tax_number")
COMPANY_RANK = {source[2]: index for index, source in enumerate(SOURCES)}


def source_key(row):
    return row["company"], row["namespace"], row["code"]


def sort_code(code):
    return tuple((0, int(part), part) if part.isascii() and part.isdigit() else
                 (1, 0, part.casefold()) for part in code.split("."))


def tax_key(value):
    key = "".join(str(value or "").split()).upper()
    return key if re.fullmatch(r"[A-Z0-9]{8,30}", key) and len(set(key)) > 1 else ""


def snapshot(supplier):
    return {key: getattr(supplier, key) for key in FIELDS}


def build_plan(files, rows):
    rows = deepcopy(rows)
    labels, prefix_conflicts = classify(rows)
    current = list(Supplier.objects.order_by("pk"))
    assigned = {
        (company, namespace, code): str(supplier) for company, namespace, code, supplier in
        SupplierDirectorySource.objects.values_list("company_subject_id", "namespace", "original_code", "supplier_id")
    }
    historical_companies = defaultdict(set)
    for supplier_id, company in SupplierImportRecord.objects.filter(active=True).exclude(
            profile__supplier_id=None).order_by().values_list("profile__supplier_id", "ledger__subject_id").distinct():
        if company:
            historical_companies[str(supplier_id)].add(company)
    linked_orders = PurchaseOrder.objects.exclude(supplier_profile_id=None)
    for supplier_id, company in linked_orders.order_by().values_list(
            "supplier_profile__supplier_id", "ledger__subject_id").distinct():
        if company:
            historical_companies[str(supplier_id)].add(company)

    candidates = [row for row in rows if row["decision"] == "candidate"]
    file_companies, same_company = defaultdict(set), defaultdict(list)
    for row in candidates:
        key = identity(row["name"])
        file_companies[key].add(row["company"])
        same_company[row["company"], key].append(row)
    by_name, by_tax = defaultdict(set), defaultdict(set)
    entries = {}
    for supplier in current:
        key = str(supplier.pk)
        entries[key] = {"id": key, "name": supplier.name, "version": supplier.row_version,
                        "before": snapshot(supplier), "after": snapshot(supplier), "sources": []}
        by_name[identity(supplier.name)].add(key)
        if tax := tax_key(supplier.tax_number):
            by_tax[tax].add(key)

    for row in sorted(candidates, key=lambda value: (COMPANY_RANK[value["company"]], sort_code(value["code"]), value["line"])):
        company, original = row["company"], row["code"]
        name, tax = identity(row["name"]), tax_key(row["tax"])
        previous_id = assigned.get(source_key(row))
        same = same_company[company, name]
        if not previous_id and len(same) > 1 and (not tax or {tax_key(r["tax"]) for r in same} != {tax}):
            row["decision"] = "review-identity"
            continue
        possible = by_tax[tax] | by_name[name] if tax else by_name[name]

        def eligible(id):
            bound = entries[id]["after"]["company_subject_id"]
            if bound:
                return bound == company
            prior = historical_companies[id]
            return not prior - {company} and (bool(prior) or file_companies[name] == {company})

        matches = {key for key in possible if eligible(key) and (
            tax and tax == tax_key(entries[key]["after"]["tax_number"])
            or ENTITY.search(row["name"]) and identity(entries[key]["name"]) == name)}
        if previous_id:
            matches = {previous_id}
        if len(matches) > 1:
            row["decision"] = "review-identity"
            continue
        key = next(iter(matches), str(uuid5(NAMESPACE_URL, f"procurement/vendor/{row['namespace']}/{original}")))
        entry = entries.get(key)
        if entry:
            attrs = entry["after"]
            if (attrs["company_subject_id"] not in ("", company)
                    or tax and tax_key(attrs["tax_number"]) not in ("", tax)
                    or previous_id and identity(entry["name"]) != name and
                    (not tax or tax != tax_key(attrs["tax_number"]))):
                row["decision"] = "review-identity"
                continue
            row["decision"] = "reuse"
        else:
            attrs = {field: "" for field in FIELDS}
            attrs["directory_disabled"] = False
            entry = entries[key] = {"id": key, "name": row["name"], "before": None, "version": None,
                                    "after": attrs, "sources": []}
            row["decision"] = "create"
        attrs.update(company_subject_id=company, company_name=row["companyName"])
        attrs["directory_disabled"] = attrs["directory_disabled"] or row["disabled"]
        for field, source, limit in (("contact_name", "contact", 100), ("contact_phone", "phone", 100),
                                     ("address", "address", 2000), ("tax_number", "tax", 80)):
            if not attrs[field] and len(row[source]) <= limit:
                attrs[field] = row[source]
        if attrs["tax_number"]:
            by_tax[tax_key(attrs["tax_number"])].add(key)
        by_name[name].add(key)
        row["supplierId"] = key
        entry["sources"].append(row)

    # When no source assigns the current record, retain it and its facts.
    location_by_name = defaultdict(set)
    for row in candidates:
        if row["prefix"] != PENDING:
            location_by_name[identity(row["name"])].add(row["prefix"])
    for entry in entries.values():
        if entry["after"]["region_prefix"]:
            continue
        evidence = {row["prefix"] for row in entry["sources"] if row["prefix"] != PENDING}
        if any(row.get("regionConflict") for row in entry["sources"]):
            evidence = set()
        elif not entry["sources"]:
            evidence = location_by_name[identity(entry["name"])] if ENTITY.search(entry["name"]) else set()
        entry["after"]["region_prefix"] = next(iter(evidence)) if len(evidence) == 1 else PENDING

    sequences = dict(SupplierRegion.objects.values_list("pk", "last_sequence"))
    numbering = {**sequences}
    numbered_entries = sorted(entries.values(), key=lambda entry: (
            COMPANY_RANK.get(entry["after"]["company_subject_id"], 3 if entry["after"]["company_subject_id"] else 4),
            entry["sources"][0]["namespace"] if entry["sources"] else "~",
            sort_code(entry["sources"][0]["code"] if entry["sources"] else entry["after"]["code"]),
            entry["sources"][0]["line"] if entry["sources"] else 0, entry["id"]))
    for entry in numbered_entries:
        if entry["before"] and entry["before"]["region_prefix"]:
            continue
        prefix = entry["after"]["region_prefix"]
        numbering[prefix] = numbering.get(prefix, 0) + 1
        entry["after"]["code"] = f"{prefix}.{numbering[prefix]:03d}"

    summary = source_summary(rows)
    return {"files": files, "summary": summary, "regions": labels, "numbering": numbering,
            "prefixConflicts": prefix_conflicts, "entries": {entry["id"]: entry for entry in numbered_entries}, "rows": rows, "sequences": sequences,
            "companyTotals": dict(Counter(entry["after"]["company_subject_id"] or "pending" for entry in entries.values())),
            "orderBaseline": list(linked_orders.order_by("pk").values_list(
                "pk", "row_version", "ledger_id", "supplier_profile_id", "generated_contract_id", "ordered_contract_id")),
            "protectedOrders": sum(1 for order in linked_orders.values_list("generated_contract_id", "ordered_contract_id")
                                   if any(order))}


def review(plan):
    """Review evidence deliberately omits contacts, phone numbers and finance fields."""
    return {"approvalDigest": signature(plan), "files": plan["files"], "summary": plan["summary"],
            "companyTotals": plan["companyTotals"], "regions": plan["regions"],
            "prefixConflicts": plan["prefixConflicts"], "protectedOrders": plan["protectedOrders"],
            "rows": [{**{key: row.get(key) for key in ("file", "line", "code", "name", "prefix", "decision", "supplierId", "regionConflict")},
                      "newCode": plan["entries"][row["supplierId"]]["after"]["code"] if row.get("supplierId") else None}
                     for row in plan["rows"]],
            "changes": [{"supplierId": e["id"], "name": e["name"], "from": e["before"]["code"] if e["before"] else None,
                         "to": e["after"]["code"], "companySubjectId": e["after"]["company_subject_id"],
                         "regionPending": e["after"]["region_prefix"] == PENDING or
                         (e["after"]["region_prefix"].endswith(".00") and
                          plan["regions"].get(e["after"]["region_prefix"]) not in {"北京", "上海", "天津", "重庆", "个人"}),
                         "disabled": e["after"]["directory_disabled"]} for e in plan["entries"].values()]}


def audit_snapshot(ctx, supplier_id, action, detail, ledger_id=None, object_type="supplier"):
    return BusinessAction.objects.create(object_id=supplier_id, object_type=object_type, action=action,
        effective_user_id=ctx.user_id, actor_user_id=ctx.actor_user_id, is_proxy=ctx.is_proxy,
        ledger_id=ledger_id, detail=detail, created_by_user_id=ctx.user_id)


def synchronize_history(ctx, plan):
    changes = []
    remapped = {key: row for key, row in plan["entries"].items() if row["before"] and
                row["before"]["code"] != row["after"]["code"]}
    supplier_by_object = {}
    orders = PurchaseOrder.objects.select_for_update(of=("self",)).exclude(supplier_profile_id=None).select_related("supplier_profile")
    for order in orders:
        key = str(order.supplier_profile.supplier_id)
        entry = remapped.get(key)
        if not entry:
            continue
        supplier_by_object[str(order.pk)] = key
        old, new = entry["before"]["code"], entry["after"]["code"]
        header = order.header or {}
        original = header.get("supplierSnapshot") or {}
        if original.get("code") != old:
            continue
        change = {"orderId": str(order.pk), "supplierId": key, "oldCode": old, "newCode": new,
                  "protected": bool(order.generated_contract_id or order.ordered_contract_id)}
        if not change["protected"]:
            change["before"] = header
            order.header = {**header, "supplierSnapshot": {**original, "code": new}}
            change["after"] = order.header
            order.row_version += 1
            order.save(update_fields=["header", "row_version", "updated_at"])
            change["version"] = order.row_version
        changes.append(change)

    audits = []
    for audit in BusinessAction.objects.select_for_update().filter(object_type__in=("supplier", "purchase", "purchaseorder")):
        key = str(audit.object_id) if audit.object_type == "supplier" else supplier_by_object.get(str(audit.object_id))
        entry = remapped.get(key)
        if not entry:
            continue
        old, new = entry["before"]["code"], entry["after"]["code"]
        before = audit.detail
        after = dict(before)
        if audit.object_type == "supplier" and after.get("code") == old:
            after["code"] = new
        if after.get("supplierCode") == old:
            after["supplierCode"] = new
        for field in ("supplierSnapshot", "snapshot"):
            value = after.get(field)
            if isinstance(value, dict) and str(value.get("id")) == key and value.get("code") == old:
                after[field] = {**value, "code": new}
        if after != before:
            audit.detail = after
            audit.save(update_fields=["detail"])
            audits.append({"id": str(audit.pk), "before": before, "after": after})
    for change in changes:
        audit_snapshot(ctx, change["orderId"], "supplier.code_corrected",
                       {key: value for key, value in change.items() if key not in ("before", "after")},
                       object_type="purchaseorder")
    return changes, audits


@transaction.atomic
def apply(ctx, files, rows, expected):
    require(ctx.can_manage_settings, "需要采购应用管理员权限", status=403)
    lock_directory()
    file_digest = signature(files)
    prior = SupplierDirectoryBatch.objects.filter(digest=file_digest).first()
    if prior and not prior.reverted_at:
        return {"batchId": str(prior.pk), "replayed": True, "summary": prior.summary}
    list(Ledger.objects.select_for_update().order_by("pk").values_list("pk", flat=True))
    list(Supplier.objects.select_for_update().order_by("pk").values_list("pk", flat=True))
    list(PurchaseOrder.objects.exclude(supplier_profile_id=None).select_for_update().order_by("pk").values_list("pk", flat=True))
    plan = build_plan(files, rows)
    require(signature(plan) == expected, "供应商或来源基线已改变，请重新演练", code="DIRECTORY_BASELINE_CHANGED", status=409)
    batch = prior or SupplierDirectoryBatch.objects.create(digest=file_digest, files=files, created_by_user_id=ctx.user_id)
    state, configured = AppConfigurationRevision.objects.get_or_create(key=DIRECTORY_KEY)
    state.revision += 1
    state.save(update_fields=["revision"])
    regions = {row.pk: row for row in SupplierRegion.objects.select_for_update()}
    SupplierRegion.objects.bulk_create([
        SupplierRegion(prefix=prefix, label=label)
        for prefix, label in plan["regions"].items() if prefix not in regions
    ])
    numbered_regions = list(SupplierRegion.objects.filter(pk__in=plan["numbering"]))
    require(len(numbered_regions) == len(plan["numbering"]), "发号地区缺失，请重新演练", status=409)
    for region in numbered_regions:
        region.last_sequence = plan["numbering"][region.pk]
    SupplierRegion.objects.bulk_update(numbered_regions, ["last_sequence"])
    before_versions, sources, created_suppliers = [], [], []
    for entry in plan["entries"].values():
        if entry["before"] and entry["before"]["code"] != entry["after"]["code"]:
            Supplier.objects.filter(pk=entry["id"]).update(code=f"recode-{entry['id']}")
    labels = {row["id"]: row["label"] for row in effective_data()["supplier"]["statuses"]}
    for entry in plan["entries"].values():
        key, attrs = entry["id"], entry["after"]
        if entry["before"]:
            if entry["before"] != attrs:
                Supplier.objects.filter(pk=key).update(**attrs, row_version=entry["version"] + 1,
                                                       updated_at=timezone.now(), updated_by_user_id=ctx.user_id)
        else:
            created_suppliers.append(Supplier(id=key, name=entry["name"], **attrs, created_by_user_id=ctx.user_id))
        if entry["before"] != attrs:
            before_versions.append({**{k: entry[k] for k in ("id", "before", "version")}, "after": attrs})
            if entry["before"]:
                sources.append(SupplierDirectorySource(supplier_id=key, batch=batch, company_subject_id=attrs["company_subject_id"],
                    namespace="procurement", original_code=entry["before"]["code"], original_name=entry["name"], created_by_user_id=ctx.user_id))
        for row in entry["sources"]:
            sources.append(SupplierDirectorySource(supplier_id=key, batch=batch, company_subject_id=row["company"],
                namespace=row["namespace"], original_code=row["code"], original_name=row["name"],
                source_line=row["line"], source_path=row["path"], created_by_user_id=ctx.user_id))
    Supplier.objects.bulk_create(created_suppliers, batch_size=500)
    SupplierLedgerProfile.objects.bulk_create([
        SupplierLedgerProfile(supplier=supplier, ledger=None, created_by_user_id=ctx.user_id,
                              cooperation_status=labels.get("supplier-status-1", "合作中"))
        for supplier in created_suppliers
    ], batch_size=500)
    existing_sources = {(company, namespace, code): supplier for company, namespace, code, supplier in
                        SupplierDirectorySource.objects.values_list("company_subject_id", "namespace", "original_code", "supplier_id")}
    pending_sources = []
    for source in sources:
        key = (source.company_subject_id, source.namespace, source.original_code)
        previous = existing_sources.get(key)
        require(not previous or str(previous) == str(source.supplier_id),
                "来源编码已经关联另一供应商，请核对映射", code="SUPPLIER_SOURCE_CONFLICT", status=409)
        if not previous:
            pending_sources.append(source)
    SupplierDirectorySource.objects.bulk_create(pending_sources)
    orders, audits = synchronize_history(ctx, plan)
    BusinessAction.objects.bulk_create([
        BusinessAction(object_id=entry["id"], object_type="supplier", action="supplier.code_corrected",
            effective_user_id=ctx.user_id, actor_user_id=ctx.actor_user_id, is_proxy=ctx.is_proxy,
            detail={"batchId": str(batch.pk), "oldCode": entry["before"]["code"], "newCode": entry["after"]["code"]},
            created_by_user_id=ctx.user_id)
        for entry in before_versions if entry["before"] and entry["before"]["code"] != entry["after"]["code"]
    ], batch_size=500)
    batch.summary = {**plan["summary"], "companies": plan["companyTotals"], "changedSuppliers": len(before_versions)}
    batch.changes = {"revision": state.revision, "configured": configured, "suppliers": before_versions,
                     "orders": orders, "audits": audits, "sequences": plan["sequences"]}
    batch.reverted_at = None
    batch.save(update_fields=["summary", "changes", "reverted_at"])
    audit_snapshot(ctx, batch.pk, "supplier.directory_import", batch.summary, object_type="supplier-directory")
    return {"batchId": str(batch.pk), "replayed": False, "summary": batch.summary}


@transaction.atomic
def revert(ctx, batch_id):
    require(ctx.can_manage_settings, "需要采购应用管理员权限", status=403)
    lock_directory()
    batch = SupplierDirectoryBatch.objects.select_for_update().get(pk=batch_id)
    if batch.reverted_at:
        return {"batchId": str(batch.pk), "replayed": True}
    changes = batch.changes
    state = AppConfigurationRevision.objects.get(key=DIRECTORY_KEY)
    require(state.revision == changes["revision"], "已有后续目录批次，须按引用情况核对后撤回", status=409)
    changes_by_id = {entry["id"]: entry for entry in changes["suppliers"]}
    suppliers = {str(row.pk): row for row in Supplier.objects.select_for_update().filter(pk__in=changes_by_id)}
    require(len(suppliers) == len(changes_by_id), "供应商目录已改变，撤回未执行", status=409)
    new_ids = []
    for key, row in suppliers.items():
        entry = changes_by_id[key]
        require(snapshot(row) == entry["after"] and row.row_version == (entry["version"] or 0) + 1,
                "供应商有后续维护，撤回未执行", status=409)
        if entry["before"] is None:
            new_ids.append(row.pk)
    if new_ids:
        from .supplier_deletion import directory_batch_references
        require(not directory_batch_references(new_ids, batch.pk),
                "本批次新供应商已有后续引用，撤回未执行", status=409)
    for entry in changes["orders"]:
        if entry["protected"]:
            continue
        order = PurchaseOrder.objects.select_for_update().get(pk=entry["orderId"])
        require(order.row_version == entry["version"] and order.header == entry["after"]
                and not order.generated_contract_id and not order.ordered_contract_id,
                "采购单已继续办理，撤回未执行", status=409)
        order.header = entry["before"]
        order.row_version += 1
        order.save(update_fields=["header", "row_version", "updated_at"])
    for entry in changes["audits"]:
        audit = BusinessAction.objects.select_for_update().get(pk=entry["id"])
        require(audit.detail == entry["after"], "审计记录已更正，撤回未执行", status=409)
        audit.detail = entry["before"]
        audit.save(update_fields=["detail"])

    batch.sources.all().delete()
    SupplierLedgerProfile.objects.filter(supplier_id__in=new_ids).delete()
    Supplier.objects.filter(pk__in=new_ids).delete()
    for key, row in suppliers.items():
        if changes_by_id[key]["before"] is not None:
            Supplier.objects.filter(pk=row.pk).update(code=f"recode-{key}")
    for key, entry in changes_by_id.items():
        if entry["before"] is not None:
            Supplier.objects.filter(pk=key).update(**entry["before"], row_version=entry["version"] + 2,
                                                   updated_at=timezone.now(), updated_by_user_id=ctx.user_id)
    if changes["configured"]:
        state.delete()
    else:
        state.revision += 1
        state.save(update_fields=["revision"])
    # Keep spent numbers reserved even when a batch is withdrawn.
    batch.reverted_at = timezone.now()
    batch.save(update_fields=["reverted_at"])
    audit_snapshot(ctx, batch.pk, "supplier.directory_import_reverted", {"batchId": str(batch.pk)},
                   object_type="supplier-directory")
    return {"batchId": str(batch.pk), "replayed": False}
