from decimal import Decimal

from ...settlement import services
from ...settlement.models import PurchaseExpense
from ...settlement.serializers import ExpenseInput
from ..rebuild.common import validated
from ..rebuild.finance import option
from .common import NOTE


def prepare(suite):
    target = suite.finance_orders[0]
    supplier = suite.profiles[2].supplier
    for state, title in [("unallocated", "加工运输费待分摊"), ("partial", "加工运输费部分分摊"),
                         ("allocated", "加工运输费已分摊"), ("void", "加工运输费已作废")]:
        result = services.create_expense(suite.ctxs["purchaser"], validated(ExpenseInput, {
            "operationId": str(suite.identity("expense:" + state)), "ledgerId": str(suite.ledger.pk),
            "category": option(suite.ledger, "options.purchaseExpenseCategories"),
            "serviceSupplierId": str(supplier.pk), "payeeSupplierId": str(supplier.pk),
            "issuerName": supplier.name, "payeeName": supplier.name, "amount": "120",
            "registeredDate": suite.today.isoformat(), "note": NOTE + "；" + title,
        }))
        expense = PurchaseExpense.objects.get(pk=result["id"])
        if state in {"partial", "allocated"}:
            services.allocate_expense(suite.ctxs["purchaser"], {"expenseId": expense.pk,
                "purchaseOrderId": target.pk, "amount": Decimal(60 if state == "partial" else 120),
                "expectedVersion": expense.row_version})
        if state == "void":
            services.void_expense(suite.ctxs["finance"], expense, NOTE, expense.row_version)
        expense.refresh_from_db()
        suite.record("expense:" + state, title, "expenses", expense,
            ["查看委外辅助费用", "分摊或作废"], purchaseOrderId=str(target.pk))
