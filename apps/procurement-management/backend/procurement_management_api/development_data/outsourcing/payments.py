"""Contract/prepayment maturity without inventing warehouse acceptance facts."""
from decimal import Decimal

from ...settlement import services
from ...settlement.models import PaymentRequest, PaymentTransaction
from ...settlement.serializers import RequestInput
from ..rebuild.common import validated
from ..rebuild.finance import option
from .common import NOTE
from .contracts import create
from .invoices import invoice


def prepare(suite):
    buyer, finance = suite.ctxs["purchaser"], suite.ctxs["finance"]
    payment_method = option(suite.ledger, "options.paymentMethods")
    labels = {
        "prepay-pool": "30%预付款待核对", "prepay-paid": "30%预付款已付待到货",
        "pool": "应付款待核对", "running": "已受理待付款", "returned": "付款退回待重提",
        "withdrawn": "付款申请已撤回", "partial": "部分付款待付余款", "done": "合同款付清",
        "corrected": "付款流水已更正", "refund": "折让后部分退款", "invoice-later": "先付后票待补票",
    }
    suite.finance_orders = []
    for index, (state, title) in enumerate(labels.items()):
        key = "payment-" + state
        order = create(suite, key, "委外结算：" + title, status="ordered", count=2, profile=index % 3)
        suite.finance_orders.append(order)
        prepay = state.startswith("prepay-")
        policy = services.policy_for(order, create=True)
        policy.note = NOTE + ("；合同约定30%预付，余款按实收入库" if prepay else "；合同约定到期结算")
        policy.prepay_percent = Decimal(30 if prepay else 0)
        policy.maturity_basis = "accepted" if prepay else "contract"
        policy.contract_due_date = None if prepay else suite.today
        policy.save()
        total = services.contract_total(order)
        amount = services.money(total * Decimal("0.30")) if prepay else total
        _, allocation = invoice(suite, key, order, state="no-original" if state == "invoice-later" else "verified")
        profile = order.supplier_profile
        result = services.create_request(buyer, validated(RequestInput, {
            "operationId": str(suite.identity(key)), "ledgerId": str(suite.ledger.pk), "kind": "goods",
            "scenario": "prepay" if prepay else "payable", "purchaseOrderId": str(order.pk),
            "supplierName": profile.supplier.name, "payeeName": profile.supplier.name,
            "bankAccount": "SIMULATED-NO-BANK-ACCOUNT", "amount": str(amount),
            "expectedPaymentDate": suite.today.isoformat(), "paymentMethod": payment_method, "note": NOTE + "；" + title,
            "lines": [{"purchaseOrderId": str(order.pk), "contractVersionId": str(order.ordered_contract_id), "amount": str(amount)}],
            "invoiceUsages": [{"invoiceAllocationId": allocation["id"], "requestLineNo": 1, "amount": str(amount)}] if allocation else [],
            "invoiceRequiredLater": allocation is None,
            "invoiceDueDate": suite.due.isoformat() if allocation is None else None,
            "invoiceOwnerUserId": buyer.user_id if allocation is None else "",
        }))
        request = PaymentRequest.objects.get(pk=result["id"])
        if state not in {"pool", "prepay-pool"}:
            action = "return" if state == "returned" else "withdraw" if state == "withdrawn" else "accept"
            services.transition_request(buyer if action == "withdraw" else finance, request, {
                "expectedVersion": request.row_version, "action": action, "reason": NOTE + "；核对收款信息"})
            request.refresh_from_db()
        if state in {"prepay-paid", "partial", "done", "corrected", "refund", "invoice-later"}:
            paid = services.money(amount / Decimal(2)) if state == "partial" else amount
            result = services.register_transaction(finance, request, {
                "expectedVersion": request.row_version, "amount": paid, "paymentDate": suite.today,
                "paymentMethod": payment_method, "bankVoucher": "DEV-OUT-SIMULATED-" + key, "note": NOTE})
            if state == "corrected":
                tx = PaymentTransaction.objects.get(pk=result["id"])
                services.correct_transaction(finance, tx, {"expectedVersion": tx.row_version,
                    "replacesTransactionId": tx.pk, "correctionReason": NOTE + "；更正模拟凭证号",
                    "amount": tx.amount, "paymentDate": suite.today, "paymentMethod": payment_method,
                    "bankVoucher": "DEV-OUT-SIMULATED-CORRECTED", "note": NOTE})
            if state == "refund":
                discount = services.money(total * Decimal("0.10"))
                services.add_adjustment(finance, {"purchaseOrderId": order.pk, "kind": "price_discount",
                    "amount": discount, "reference": "DEV-OUT-DISCOUNT", "reason": NOTE,
                    "redInvoiceDueDate": suite.due})
                services.receive_refund(finance, {"purchaseOrderId": order.pk, "amount": services.money(discount / 2),
                    "receivedDate": suite.today, "bankReference": "DEV-OUT-SIMULATED-REFUND", "note": NOTE})
        request.refresh_from_db()
        suite.record(key + ":request", "委外结算：" + title, "payments", request,
            ["查看申请与票据", "受理或退回", "登记付款", "流水更正", "查看退款"], purchaseOrderId=str(order.pk))
