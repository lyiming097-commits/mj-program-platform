"""Recheck current payable capacity when finance accepts or records a payment."""
from decimal import Decimal

from ..attachments.models import AttachmentLink
from ..shared.errors import require

ZERO = Decimal("0.000000")


def require_payable(request):
    if request.flow_version == 3:
        from .v3_payments import require_payable as v3_require
        return v3_require(request)
    from .services import money, require_request_evidence, summary

    require(request.bank_account.strip() and request.bank_account != "供应商对公账户", "请补充真实收款账户")
    lines = list(request.lines.select_related("purchase_order", "expense").all())
    order_lines = {}
    for line in lines:
        if line.purchase_order_id:
            order_lines.setdefault(line.purchase_order_id, []).append(line)
    for related in order_lines.values():
        order = related[0].purchase_order
        require(order.ordered_contract_id or order.status in {"approved", "ordered"}, "采购单尚未完成审批")
        require(all(not line.contract_version_id or line.contract_version_id == order.ordered_contract_id for line in related),
                "采购合同版本已变化，请退回后重新申请")
        own_amount = sum((line.amount for line in related), ZERO)
        own_paid = sum((entry.amount for line in related
                        for entry in line.transaction_lines.filter(transaction__is_void=False)), ZERO)
        own_reserved = max(ZERO, own_amount - own_paid)
        current = summary(order)
        other_reserved = max(ZERO, money(current["reserved"]) - own_reserved)
        capacity = max(ZERO, money(current["matured"]) - money(current["paid"]) - other_reserved)
        require(own_reserved <= capacity, "合格入库、结算约定或扣减金额已变化，本申请超过当前可付金额",
                code="PAYABLE_CHANGED")
    if request.invoice_required_later and request.expense_id:
        require(request.expense.invoice_later and request.expense.invoice_later_approved_at,
                "辅费先付后票尚未获得财务批准")
    require_request_evidence(request)
    # Historical applications still require their original evidence after type removal.
    if request.scenario == "staged" and request.installment == "balance" and any(
            (line.source_snapshot or {}).get("warehouseReceiptNumber") for line in lines):
        require(AttachmentLink.objects.filter(object_type="payment", object_id=request.pk).exists(),
                "请先补齐尾款申请的外购入库单附件", code="PAYMENT_EVIDENCE_REQUIRED")
    if not request.invoice_required_later:
        for usage in request.invoice_usages.select_related("invoice"):
            require(usage.invoice.status == "verified" and AttachmentLink.objects.filter(
                object_type="invoice", object_id=usage.invoice_id).exists(),
                "关联发票已退回或缺少原件，请重新核验后办理", code="INVOICE_EVIDENCE_REQUIRED")
