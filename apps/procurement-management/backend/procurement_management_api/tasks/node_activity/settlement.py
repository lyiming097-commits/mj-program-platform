"""Reuse authorized closeout facts; never repeat shared document totals as task amounts."""


def settlement_events(task, closeout, events):
    if not closeout.get("canView"):
        return
    for row in closeout.get("expenses", []):
        if row.get("ledgerId") != str(task.ledger_id):
            continue
        common = {"number": row["number"]}
        events.add(f"expense:{row['id']}", "expense", "登记采购辅费", row["createdAt"],
                   user=row.get("createdByUserId"), result=row.get("category", ""), action="expense_registered", **common)
        if row.get("voidedAt"):
            events.add(f"expense-void:{row['id']}", "expense", "作废采购辅费", row["voidedAt"],
                       user=row.get("voidedByUserId"), action="expense_voided", **common)
    for row in closeout.get("invoices", []):
        if row.get("ledgerId") != str(task.ledger_id):
            continue
        common = {"number": row["invoiceNumber"]}
        events.add(f"invoice:{row['id']}", "invoice", "登记进项发票", row["createdAt"],
                   user=row.get("createdByUserId"), action="invoice_registered", **common)
        for review in row.get("reviews", []):
            if review.get("ledgerId") != str(task.ledger_id):
                continue
            events.add(f"invoice-review:{review['id']}", "invoice",
                       "发票核验通过" if review["result"] == "verified" else "发票核验退回",
                       review["reviewedAt"], user=review.get("reviewedByUserId"),
                       result=review.get("reason", ""), action="invoice_reviewed", **common)
        if row.get("voidedAt"):
            events.add(f"invoice-void:{row['id']}", "invoice", "作废进项发票", row["voidedAt"],
                       user=row.get("voidedByUserId"), action="invoice_voided", **common)
    for row in closeout.get("requests", []):
        if row.get("ledgerId") != str(task.ledger_id):
            continue
        common = {"number": row["number"]}
        events.add(f"payment-request:{row['id']}", "payment", "提交付款申请", row["createdAt"],
                   user=row.get("requesterUserId"), action="payment_requested", **common)
        for field, text, user in [("acceptedAt", "财务受理付款申请", row.get("acceptedByUserId")),
                                  ("returnedAt", "财务退回付款申请", None),
                                  ("withdrawnAt", "撤回付款申请", None)]:
            if row.get(field):
                events.add(f"payment-{field}:{row['id']}", "payment", text, row[field], user=user,
                           result=row.get("returnReason", "") if field == "returnedAt" else "",
                           action=f"payment_{field}", **common)
        for tx in row.get("transactions", []):
            if tx.get("ledgerId") != str(task.ledger_id):
                continue
            events.add(f"payment:{tx['id']}", "payment", "登记实际付款", tx["registeredAt"],
                       user=tx.get("registeredByUserId"), number=tx["number"], time_label="登记时间",
                       result=f"付款日期：{tx['paymentDate']}", action="payment_registered")
            if tx.get("correctedAt"):
                events.add(f"payment-correction:{tx['id']}", "payment", "更正付款流水", tx["correctedAt"],
                           number=tx["number"], result=tx.get("correctionReason", ""), action="payment_corrected")
