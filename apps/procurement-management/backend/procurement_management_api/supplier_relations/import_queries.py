"""Read retained supplier profiles and historical records for active pages."""
from decimal import Decimal

from django.db.models import Q

from ..shared.errors import require
from .import_models import SupplierImportProfile, SupplierImportRecord

PROFILE_FIELDS = {"contact": "contact", "phone": "phone", "buyer": "buyer", "settlement": "settlement", "accountPeriod": "account_period", "paymentMethod": "payment_method", "note": "note"}


def profiles_for(ctx, supplier_id, ledger_id=None):
    ctx.require_business()
    return SupplierImportProfile.objects.filter(active=True).select_related("supplier", "ledger").filter(
        Q(supplier_id=supplier_id) | Q(pk=supplier_id, supplier__isnull=True))


def require_supplier(ctx, supplier_id, ledger_id=None):
    from .queries import supplier_for
    from ..catalogs.models import Supplier
    require((ctx.can_use_business and Supplier.objects.filter(pk=supplier_id).exists()) or
            supplier_for(ctx, supplier_id, ledger_id).exists() or profiles_for(ctx, supplier_id, ledger_id).exists(),
            "供应商不存在或无权访问", code="NOT_FOUND", status=404)


def import_record_row(row):
    return {"id": str(row.pk), "factType": row.kind, "factDate": row.record_date.isoformat(),
            "label": row.number, "number": row.number, "content": row.content,
            "amount": str(row.amount) if row.amount is not None else None, "status": row.status, "displayStatus": row.status or "历史记录",
            "buyer": row.buyer, "note": row.note, "imported": True, "batchId": str(row.batch_id),
            "ledgerId": str(row.ledger_id), "ledgerName": row.ledger.name, "ledgerCode": row.ledger.code}


def history_records(ctx, supplier_id, params):
    rows = SupplierImportRecord.objects.filter(profile__in=profiles_for(ctx, supplier_id), active=True).select_related("ledger")
    if params.get("startDate"):
        rows = rows.filter(record_date__gte=params["startDate"])
    if params.get("endDate"):
        rows = rows.filter(record_date__lte=params["endDate"])
    return [import_record_row(row) for row in rows.order_by("-record_date", "-created_at", "pk")]


def history_summary(ctx, supplier_id, params):
    profiles = list(profiles_for(ctx, supplier_id, params.get("ledgerId")))
    rows = history_records(ctx, supplier_id, params)
    if not profiles and not rows:
        return None
    return {"profiles": [{"id": str(p.pk), "ledgerId": str(p.ledger_id), "ledgerName": p.ledger.name,
                           **{key: getattr(p, field) for key, field in PROFILE_FIELDS.items()}} for p in profiles],
            "recordCount": len(rows), "totals": {kind: str(sum((Decimal(row["amount"] or "0") for row in rows if row["factType"] == kind), Decimal(0)))
                                                   for kind in ("采购订单", "付款", "进项发票", "退货")}}

