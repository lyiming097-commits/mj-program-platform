"""Archive checks use saved quantities and balances, never UI checkboxes."""
from decimal import Decimal

from .closeout_projection import ZERO, expense_balance, facts, outbound, verified_amount
from ..settlement.expense_workspace import cost_complete

CHECK_LABELS = ["产品出库", "采购单及审批", "仓库入库与质量", "采购辅助费用", "货款与辅费发票", "货款与辅费付款", "退款与红字凭据"]


def financial_completion(data):
    """Shared invoice/payment completion, independent of the reader's role."""
    orders, flow = data["orders"], data["flow"]
    expenses = [row for row in data["expenses"] if row.status == "registered"]
    approved = all(order.ordered_at or order.status in {"approved", "ordered"} for order in orders)
    ready = (not orders and bool(flow and flow.no_external_purchase)) or bool(orders) and approved
    invoice = ready and all(verified_amount(data["invoices"], order_id=order.pk) >= Decimal(summary["netTotal"])
                           for order, summary in zip(orders, data["summaries"]))
    invoice &= all(verified_amount(data["invoices"], expense_id=row.pk) >= row.amount for row in expenses)
    payment = ready and all(Decimal(summary["unpaid"]) == 0 for summary in data["summaries"])
    payment &= all(Decimal(expense_balance(row, data["requests"])["unpaid"]) == 0 for row in expenses)
    # Supplier settlement and employee reimbursement are separate obligations.
    advance_paid = {}
    for request in data['requests']:
        for tx in request.transactions.all():
            if tx.is_void:
                continue
            line_ids = {line.pk: line.employee_advance_id for line in request.lines.all() if line.employee_advance_id}
            for line in tx.lines.all():
                advance_id = line_ids.get(line.request_line_id)
                if advance_id:
                    advance_paid[advance_id] = advance_paid.get(advance_id, ZERO) + line.amount
    payment &= all(advance_paid.get(row.pk, ZERO) >= row.amount for row in data.get('advances', []))
    return {"invoice": bool(invoice), "payment": bool(payment)}


def evaluate(task):
    data = facts(task)
    orders, flow = data["orders"], data["flow"]
    expenses = [row for row in data["expenses"] if row.status == "registered"]
    external_exempt = not orders and bool(flow and flow.no_external_purchase)
    approved = sum(bool(order.ordered_at or order.status in {"approved", "ordered"}) for order in orders)
    # Empty financial records are pending until the absence of external buying
    # has been explicitly confirmed. Existing purchases must be approved first.
    receipt_checks = []
    for order in orders:
        for line in order.lines.all():
            receipts = [row for row in data["warehouse"] if row.order_line_id == line.pk and row.kind == "purchase_receipt"]
            # Net qualified stock plus warehouse-confirmed returns reconcile the
            # order. A return plan or a manual registration is not a stock fact.
            stored = sum((row.qualified_quantity for row in receipts), ZERO)
            returned = sum((Decimal(str((row.source_snapshot or {}).get("returnedPostedQuantity", 0)))
                            + Decimal(str((row.source_snapshot or {}).get("returnedUnpostedQuantity", 0))) for row in receipts), ZERO)
            abnormal = sum((max(ZERO, row.abnormal_quantity-Decimal(str((row.source_snapshot or {}).get("returnedUnpostedQuantity", 0)))) for row in receipts), ZERO)
            inspected = all(not row.inspection_required or row.inspected_quantity >= row.received_quantity for row in receipts)
            receipt_checks.append(bool(receipts and stored+returned >= line.quantity and not abnormal and inspected))
    financial = financial_completion(data)
    invoice_done, payment_done = financial["invoice"], financial["payment"]
    refunds_done = invoice_done and payment_done and not data["returns"] and all(Decimal(balance["refund"]) == 0 for balance in data["summaries"])
    refunds_done &= all(bool(row.red_invoice_reference) for row in data["adjustments"])
    shipping_done = outbound(task, data["warehouse"])
    rows = [
        (shipping_done, "本任务产品已完成出库" if shipping_done else "尚有产品未完成出库"),
        (external_exempt or bool(orders) and approved == len(orders), "已确认无外部采购" if external_exempt else f"{approved}/{len(orders)} 份采购单已审批"),
        (all(receipt_checks), f"{sum(receipt_checks)}/{len(receipt_checks)} 项合格入库与已确认退货数量已核对"),
        (bool(flow and flow.expense_confirmed_at) and all(cost_complete(row) for row in expenses),
         "辅费已确认" if flow and flow.expense_confirmed_at and all(cost_complete(row) for row in expenses) else "辅费待登记 / 核对或产品成本待分摊"),
        (invoice_done, "货款与辅费发票已核验" if invoice_done else "尚有未收票或未核验金额"),
        (payment_done, "货款、辅费及员工报销已付清" if payment_done else "尚有未付款或员工未报销金额"),
        (refunds_done, "退货、退款和红字凭据已核对" if refunds_done else "尚有未办结退货、退款或红字凭据"),
    ]
    labels = list(CHECK_LABELS)
    from .execution_modes import has_direct
    if has_direct(task):
        from .direct_purchase_progress import product_facts
        products = list(task.products.filter(execution_mode="direct_purchase"))
        covered = bool(products) and all(product_facts(product)["orderedQuantity"] >= product.quantity for product in products)
        covered = covered and shipping_done
        rows[0] = (covered, "全部需求已采购并完成出库" if covered else "尚有需求未完成采购或出库")
        rows[2] = (bool(receipt_checks) and all(receipt_checks), rows[2][1])
    if orders:
        labels[2] = "仓库入库与退货"
    return [{"key": label, "label": label, "done": bool(done), "detail": detail} for label, (done, detail) in zip(labels, rows)]
