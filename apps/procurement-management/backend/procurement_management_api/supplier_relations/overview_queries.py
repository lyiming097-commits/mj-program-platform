from decimal import Decimal

from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..shared.serializers import record
from .financials import financial_summary
from .import_queries import history_summary, profiles_for
from .models import SupplierAgreement
from .settlement_profiles import settlement_profile


def overview(ctx, supplier_id, params):
    from .queries import agreement_row, order_date, order_queryset, supplier_for
    ledger_id = None
    orders = list(order_queryset(ctx, ledger_id, supplier_id))
    start, end = params.get("startDate"), params.get("endDate")
    selected = [o for o in orders if (not start or order_date(o) >= start) and (not end or order_date(o) <= end)]
    finance = financial_summary(selected)
    agreements = SupplierAgreement.objects.filter(supplier_id=supplier_id, supplier_id__in=supplier_for(ctx, supplier_id).values("supplier_id")).prefetch_related("receipts")
    names = {str(e.get("userId")): e.get("name") or e.get("rawName") or "" for e in ctx.employees}
    from .return_queries import rows_for
    from django.utils import timezone
    agreements = list(agreements)
    return_rows = {x['id']: x for x in rows_for([a for a in agreements if a.return_category], timezone.now())}
    rows = [{**(return_rows[str(a.pk)] if a.return_category else agreement_row(a)), "ownerName": names.get(a.owner_user_id, "未记录")} for a in agreements]
    supplier = Supplier.objects.filter(pk=supplier_id).first()
    imported = profiles_for(ctx, supplier_id, ledger_id).first() if not supplier else None
    supplier_data = record(supplier) if supplier else {"id": str(imported.pk), "name": imported.name, "importedOnly": True}
    supplier_data['buyerText'] = '、'.join(sorted({names.get(o.buyer_user_id, o.buyer_user_id) for o in orders if o.buyer_user_id})) or (imported.buyer if imported else '') or '未指定'
    return {"capabilities": {"sharedSupplierRelations": 1,
                             "canMaintainDefaultsAndAgreements": bool(supplier and SupplierLedgerProfile.objects.filter(supplier_id=supplier_id).exists())},
            "supplier": supplier_data,
            "statistics": {"purchaseTotal": finance["orderAmount"], "paidAmount": finance["paidAmount"], "unpaidAmount": finance["unpaidAmount"], "unbilledAmount": finance["invoiceUnissuedAmount"], "orderCount": len(selected)},
            "financialSummary": finance, "dateRange": {"startDate": start.isoformat() if start else None, "endDate": end.isoformat() if end else None},
            "settlementDefault": settlement_profile(ctx, supplier_id, ledger_id), "agreements": rows,
            "importSummary": history_summary(ctx, supplier_id, params)}
