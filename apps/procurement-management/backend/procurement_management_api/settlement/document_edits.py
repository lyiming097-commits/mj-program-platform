"""Document identity locks preserve financial references while allowing notes."""
from django.db.models import Q

from ..shared.errors import require
from .models import PaymentRequest


def allocation_signature(rows, *, input=False):
    from .services import money
    return sorted((str(row.get("purchaseOrderId") or ""), str(row.get("taskId") or ""), money(row["amount"]))
                  if input else (str(row.purchase_order_id or ""), str(row.task_id or ""), money(row.amount))
                  for row in rows)


def expense_locks(expense):
    payment = expense.employee_advances.exists() or PaymentRequest.objects.filter(Q(expense=expense) | Q(lines__expense=expense)).exclude(
        status__in=["withdrawn", "returned", "cancelled"]).exists()
    return {"paymentLocked": payment,
            "identityLocked": payment or expense.invoice_allocations.exclude(invoice__status="void").exists()}


def validate_expense_edit(expense, data):
    from .services import money
    locks = expense_locks(expense)
    if locks["identityLocked"]:
        require(money(data["amount"]) == money(expense.amount) and data["issuerName"] == expense.issuer_name,
                "已关联发票或付款的辅费金额及开票方不能修改")
    if locks["paymentLocked"]:
        require(data["category"] == expense.category and data["payeeName"] == expense.payee_name
                and bool(data.get("invoiceLater", False)) == expense.invoice_later
                and data.get('bankName', '') == expense.bank_name and data.get('bankAccount', '') == expense.bank_account,
                "已申请付款的辅费类别、收款方及付款资料已锁定")
        for key, field in [('settlementText','settlement_text'), ('monthlyDays','monthly_days'),
                           ('settlementPeriod','settlement_period'), ('fundingMethod','funding_method'),
                           ('plannedDate','planned_date'), ('plannedDateManual','planned_date_manual'), ('occurredDate','occurred_date'), ('paymentMethod','payment_method'), ('settlementMode','settlement_mode'), ('monthlyRule','monthly_rule'), ('monthlyDay','monthly_day')]:
            if key in data:
                require(data[key] == getattr(expense, field), '已申请付款的费用结算条件已冻结')
        if "allocations" in data:
            require(allocation_signature(data["allocations"], input=True) == allocation_signature(expense.allocations.all()),
                    "已申请付款的辅费分摊不能修改")
