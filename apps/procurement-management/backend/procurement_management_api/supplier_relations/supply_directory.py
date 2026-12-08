"""Global supplier directory filters, independent of purchase aggregates."""

from ..settings.resolver import effective_data
from .models import SupplierSettlementDefault
from .queries import supplier_profiles
from .supply_queries import suppliers


def query(ctx, params):
    rows = suppliers(ctx)
    companies = list(rows.exclude(company_subject_id="").order_by("company_name", "company_subject_id")
                     .values("company_subject_id", "company_name").distinct())
    if company := params.get("companySubjectId"):
        rows = rows.filter(company_subject_id="" if company == "pending" else company)
    total = rows.count()
    labels = {row["id"]: row["label"] for row in effective_data()["supplier"]["statuses"]}
    defaults = {
        supplier_id: method
        for supplier_id, method in SupplierSettlementDefault.objects.filter(supplier__in=rows).values_list(
            "supplier_id", "settlement_method"
        )
    }
    statuses, methods, matching = set(), set(), set()
    cooperation, settlement = params.get("cooperation"), params.get("settlementMethod")
    profiles = supplier_profiles(ctx).filter(supplier__in=rows).values(
        "supplier_id", "ledger_id", "cooperation_status", "cooperation_status_key", "settlement_snapshot"
    )
    for profile in profiles:
        status = labels.get(profile["cooperation_status_key"], profile["cooperation_status"])
        snapshot = profile["settlement_snapshot"] or {}
        method = defaults.get(
            profile["supplier_id"],
            snapshot.get("settlementMethod", snapshot.get("method", "")),
        )
        if status:
            statuses.add(status)
        if method:
            methods.add(method)
        # Both conditions must match the shared supplier profile.
        if (not cooperation or status == cooperation) and (not settlement or method == settlement):
            matching.add(profile["supplier_id"])
    if cooperation or settlement:
        rows = rows.filter(pk__in=matching)
    if params.get("q"):
        rows = rows.filter(pk__in=suppliers(ctx, params["q"]))
    if params.get("supplierId"):
        rows = rows.filter(pk=params["supplierId"])
    return rows, {
        "unfilteredTotal": total,
        "companies": [{"id": row["company_subject_id"], "name": row["company_name"]} for row in companies],
        "filterOptions": {"cooperationStatuses": sorted(statuses), "settlementMethods": sorted(methods)},
    }
