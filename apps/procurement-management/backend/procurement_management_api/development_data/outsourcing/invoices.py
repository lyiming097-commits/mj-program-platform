"""Watermarked invoice originals and real allocation/review transitions."""
from decimal import Decimal

from ...settlement import services
from ...settlement.models import InputInvoice
from ...settlement.serializers import InvoiceInput
from ..rebuild.common import validated
from ..rebuild.finance import option
from .common import NOTE
from .contracts import create


def invoice(suite, key, order, *, state="verified"):
    total = services.contract_total(order)
    profile, buyer = order.supplier_profile, suite.ctxs["purchaser"]
    result = services.create_invoice(buyer, validated(InvoiceInput, {
        "operationId": str(suite.identity("invoice:" + key)), "ledgerId": str(suite.ledger.pk),
        "invoiceNumber": "DEV-OUT-INV-" + key.upper(), "issuerSupplierId": str(profile.supplier_id),
        "issuerName": profile.supplier.name, "invoiceType": option(suite.ledger, "options.invoiceTypes"),
        "invoiceDate": suite.today.isoformat(), "purpose": "goods", "totalAmount": str(total), "note": NOTE,
    }))
    row = InputInvoice.objects.get(pk=result["id"])
    allocation = None
    if state != "no-original":
        suite.pdf(row, "invoice", "模拟委外发票-" + key,
            [f"发票号码：{row.invoice_number}", f"金额：{total}", f"关联合同：{order.number}"])
        amount = services.money(total / Decimal(2)) if state == "partial" else total
        allocation = services.allocate_invoice(buyer, {"invoiceId": row.pk, "purchaseOrderId": order.pk,
            "contractVersionId": order.ordered_contract_id, "amount": amount, "expectedVersion": row.row_version})
        row.refresh_from_db()
    if state in {"verified", "rejected"}:
        services.review_invoice(suite.ctxs["finance"], row, {
            "expectedVersion": row.row_version, "result": state, "reason": NOTE + "；票面信息校对"})
        row.refresh_from_db()
    if state == "void":
        services.void_invoice(suite.ctxs["finance"], row, NOTE, row.row_version)
        row.refresh_from_db()
    suite.record("invoice:" + key, "委外发票：" + state, "invoices", row,
        ["查看模拟原件", "分摊", "核验或退回", "查看核验历史"], purchaseOrderId=str(order.pk))
    return row, allocation


def prepare(suite):
    for index, (state, title) in enumerate([
        ("no-original", "缺原件待上传"), ("partial", "部分分摊待补齐"),
        ("rejected", "核验退回待更正"), ("void", "发票已作废"),
    ]):
        order = create(suite, "invoice-" + state, "委外发票：" + title,
            status="ordered", count=2, profile=index % 3)
        invoice(suite, state, order, state=state)
