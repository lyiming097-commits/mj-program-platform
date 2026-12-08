from ..catalogs.models import SupplierLedgerProfile
from ..settlement.models import PaymentRequest, PurchaseExpense
from .models import SupplierSettlementDefault
from .import_queries import profiles_for


def _source(source, label, ledger, method="", terms="", payment="", note="", version=None):
    if method or terms or payment or note or source == "custom":
        return {"source": source, "sourceLabel": label, "ledgerId": str(ledger) if ledger else "", "settlementMethod": method, "settlementTerms": terms, "paymentMethod": payment, "note": note, "version": version}
    return None


def settlement_sources(supplier_id, ledger_id=None, *, ctx=None):
    from .queries import order_queryset
    sources = []
    defaults = SupplierSettlementDefault.objects.filter(supplier_id=supplier_id)
    profiles = SupplierLedgerProfile.objects.filter(supplier_id=supplier_id)
    ledger_id = None
    def add(source, label, ledger, method="", terms="", payment="", note="", version=None):
        candidate = _source(source, label, ledger, method, terms, payment, note, version)
        if candidate is not None:
            sources.append(candidate)
    for row in defaults:
        add("custom", "人工默认值", None, row.settlement_method, row.settlement_terms, row.payment_method, row.note, str(row.row_version))
    if ctx:
        orders = list(order_queryset(ctx, ledger_id, supplier_id).order_by("-ordered_at", "-created_at"))
        for order in orders:
            contract = order.ordered_contract or order.generated_contract
            header = contract.header_snapshot if contract else order.header
            add("order", "采购订单约定", order.ledger_id, header.get("settlementMethod", ""), header.get("settlementTerms", header.get("paymentTerms", "")), header.get("paymentMethod", ""))
        for row in PaymentRequest.objects.filter(purchase_order__in=orders).exclude(settlement_text="").order_by("-requested_date", "-created_at"):
            add("payment", "付款记录约定", row.ledger_id, row.settlement_text, f"{row.monthly_days}天" if row.monthly_days else row.settlement_text, row.payment_method)
        for row in PurchaseExpense.objects.filter(allocations__purchase_order__in=orders).exclude(settlement_text="").distinct().order_by("-registered_date", "-created_at"):
            add("expense", "辅费结算约定", row.ledger_id, row.settlement_text, f"{row.monthly_days}天" if row.monthly_days else row.settlement_text, row.payment_method)
        for row in profiles_for(ctx, supplier_id, ledger_id):
            add("import", "导入供应商资料", row.ledger_id, row.settlement, row.account_period, row.payment_method, row.note)
    for profile in profiles:
        snapshot = profile.settlement_snapshot or {}
        add("catalog", "供应商目录快照", None, snapshot.get("settlementMethod", snapshot.get("method", "")), snapshot.get("settlementTerms", snapshot.get("terms", "")), snapshot.get("paymentMethod", ""), snapshot.get("note", ""))
    # Preserve useful source labels without repeating identical history for every order.
    return list({tuple(row.items()): row for row in sources}.values())


def settlement_profile(ctx, supplier_id, ledger_id=None):
    sources = settlement_sources(supplier_id, ledger_id, ctx=ctx)
    current = sources[0] if sources else {"settlementMethod": "", "settlementTerms": "", "paymentMethod": "", "note": "", "sourceLabel": "暂无结算约定"}
    historical = {row["settlementTerms"] or row["settlementMethod"] for row in sources if row["source"] == "order"}
    across_ledgers = {(row["settlementMethod"], row["settlementTerms"], row["paymentMethod"]) for row in sources if row["source"] == "custom"}
    return {"sources": sources, "effective": current, "mixed": len(historical) > 1 or not ledger_id and len(across_ledgers) > 1}
