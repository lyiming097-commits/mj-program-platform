from decimal import Decimal

from ...settlement import services
from ...settlement.models import InputInvoice, PaymentDraft, PaymentRequest, PaymentTransaction, PurchaseExpense
from ...settlement.serializers import DraftInput, ExpenseInput, InvoiceInput, RequestInput
from ..rebuild.common import validated
from ..rebuild.finance import option
from .common import NOTE, identity
from .purchases import create


def invoice(suite, key, order, *, state="verified"):
    profile, buyer = order.supplier_profile, suite.ctxs["purchaser"]
    result = services.create_invoice(buyer, validated(InvoiceInput, {
        "operationId": str(identity("invoice:" + key)), "ledgerId": str(suite.ledger.pk),
        "invoiceNumber": "DEV-SC-INV-" + key.upper(), "issuerSupplierId": str(profile.supplier_id),
        "issuerName": profile.supplier.name, "invoiceType": option(suite.ledger, "options.invoiceTypes"),
        "invoiceDate": suite.today.isoformat(), "purpose": "goods", "totalAmount": "1000", "note": NOTE,
    }))
    row = InputInvoice.objects.get(pk=result["id"])
    allocation = None
    if state != "no-original":
        suite.pdf(row, "invoice", "模拟发票-" + key, [f"发票号码：{row.invoice_number}", "金额：1000.00"])
        allocation = services.allocate_invoice(buyer, {"invoiceId": row.pk, "purchaseOrderId": order.pk,
            "amount": Decimal(400 if state == "partial" else 1000), "expectedVersion": row.row_version})
        row.refresh_from_db()
    if state in {"verified", "rejected"}:
        services.review_invoice(suite.ctxs["finance"], row, {
            "expectedVersion": row.row_version, "result": state, "reason": NOTE + "；票面信息校对"})
        row.refresh_from_db()
    if state == "void":
        services.void_invoice(suite.ctxs["finance"], row, NOTE, row.row_version)
        row.refresh_from_db()
    suite.record("invoice:" + key, "发票：" + state, "settlement", row,
        ["查看模拟原件", "分摊", "核验或退回", "查看核验历史"], purchaseOrderId=str(order.pk))
    return row, allocation


def prepare(suite):
    buyer, finance = suite.ctxs["purchaser"], suite.ctxs["finance"]
    payment_method = option(suite.ledger, "options.paymentMethods")
    suite.finance_orders = []
    labels = {"pool": "付款待核对", "running": "已受理待付款", "returned": "付款退回待重提",
        "withdrawn": "付款已撤回", "partial": "部分付款待付余款", "done": "已付清",
        "corrected": "付款流水已更正", "refund": "折让后部分退款待收余款"}
    for state in ("pool", "running", "returned", "withdrawn", "partial", "done", "corrected", "refund"):
        key = "payment-" + state
        order = create(suite, key, labels[state], status="ordered", price="100", category="settlement")
        suite.finance_orders.append(order)
        # Explicit contract maturity exercises payable settlement without
        # inventing qualified inventory or warehouse receipt facts.
        policy = services.policy_for(order, create=True)
        policy.maturity_basis, policy.contract_due_date, policy.note = "contract", suite.today, NOTE
        policy.save()
        _, allocation = invoice(suite, key, order)
        profile = order.supplier_profile
        result = services.create_request(buyer, validated(RequestInput, {
            "operationId": str(identity(key)), "ledgerId": str(suite.ledger.pk), "kind": "goods",
            "scenario": "payable", "purchaseOrderId": str(order.pk),
            "supplierName": profile.supplier.name, "payeeName": profile.supplier.name,
            "bankAccount": "SIMULATED-NO-BANK-ACCOUNT", "amount": "1000",
            "expectedPaymentDate": suite.today.isoformat(), "paymentMethod": payment_method, "note": NOTE,
            "lines": [{"purchaseOrderId": str(order.pk), "amount": "1000"}],
            "invoiceUsages": [{"invoiceAllocationId": allocation["id"], "requestLineNo": 1, "amount": "1000"}],
        }))
        request = PaymentRequest.objects.get(pk=result["id"])
        if state != "pool":
            action = "return" if state == "returned" else "withdraw" if state == "withdrawn" else "accept"
            services.transition_request(buyer if action == "withdraw" else finance, request, {
                "expectedVersion": request.row_version, "action": action, "reason": NOTE + "；核对收款信息"})
            request.refresh_from_db()
        if state in {"partial", "done", "corrected", "refund"}:
            result = services.register_transaction(finance, request, {
                "expectedVersion": request.row_version, "amount": Decimal(400 if state == "partial" else 1000),
                "paymentDate": suite.today, "paymentMethod": payment_method,
                "bankVoucher": "DEV-SIMULATED-" + key, "note": NOTE})
            if state == "corrected":
                tx = PaymentTransaction.objects.get(pk=result["id"])
                services.correct_transaction(finance, tx, {"expectedVersion": tx.row_version,
                    "replacesTransactionId": tx.pk, "correctionReason": NOTE + "；更正凭证号",
                    "amount": tx.amount, "paymentDate": suite.today, "paymentMethod": payment_method,
                    "bankVoucher": "DEV-SIMULATED-CORRECTED", "note": NOTE})
            if state == "refund":
                services.add_adjustment(finance, {"purchaseOrderId": order.pk, "kind": "price_discount",
                    "amount": Decimal(100), "reference": "DEV-SC-DISCOUNT", "reason": NOTE,
                    "redInvoiceDueDate": suite.due})
                services.receive_refund(finance, {"purchaseOrderId": order.pk, "amount": Decimal(40),
                    "receivedDate": suite.today, "bankReference": "DEV-SIMULATED-REFUND", "note": NOTE})
        request.refresh_from_db()
        suite.record(key + ":request", labels[state], "settlement", request,
            ["查看申请与票据", "受理或退回", "登记付款", "流水更正", "查看退款"], purchaseOrderId=str(order.pk))
    for state in ("no-original", "partial", "rejected", "void"):
        order = create(suite, "invoice-" + state, "发票待办：" + state,
            status="ordered", price="100", category="settlement")
        invoice(suite, state, order, state=state)
    target = suite.finance_orders[0]
    for index, state in enumerate(("unallocated", "partial", "allocated", "void")):
        result = services.create_expense(buyer, validated(ExpenseInput, {
            "operationId": str(identity("expense:" + state)), "ledgerId": str(suite.ledger.pk),
            "category": option(suite.ledger, "options.purchaseExpenseCategories"),
            "serviceSupplierId": str(suite.profiles[3].supplier_id),
            "payeeSupplierId": str(suite.profiles[3].supplier_id), "issuerName": suite.profiles[3].supplier.name,
            "payeeName": suite.profiles[3].supplier.name, "amount": "120",
            "registeredDate": suite.today.isoformat(), "note": NOTE + "；" + state,
        }))
        expense = PurchaseExpense.objects.get(pk=result["id"])
        if state in {"partial", "allocated"}:
            services.allocate_expense(buyer, {"expenseId": expense.pk, "purchaseOrderId": target.pk,
                "amount": Decimal(60 if state == "partial" else 120), "expectedVersion": expense.row_version})
        if state == "void":
            services.void_expense(finance, expense, NOTE, expense.row_version)
        expense.refresh_from_db()
        suite.record("expense:" + state, "采购辅费：" + state, "settlement", expense,
            ["编辑费用", "分摊", "申请付款", "作废及历史"])
    result = services.create_draft(buyer, validated(DraftInput, {
        "operationId": str(identity("non-order-draft")), "ledgerId": str(suite.ledger.pk),
        "supplierName": suite.profiles[3].supplier.name, "payeeName": suite.profiles[3].supplier.name,
        "bankAccount": "SIMULATED-NO-BANK-ACCOUNT", "amount": "80",
        "expectedPaymentDate": suite.today.isoformat(), "paymentMethod": payment_method,
        "note": NOTE, "lines": [{"subject": "开发模拟独立服务", "amount": "80"}],
    }))
    suite.record("non-order-draft", "独立款项草稿", "settlement", PaymentDraft.objects.get(pk=result["id"]),
        ["编辑草稿", "提交独立付款", "取消草稿"])
