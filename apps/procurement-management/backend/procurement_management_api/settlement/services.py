from ..shared.money import precise
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..access.permissions import visible_purchases
from ..catalogs.models import Ledger, Supplier, SupplierLedgerProfile
from ..catalogs.supplier_locks import lock_payment_supplier
from ..supplier_relations.models import AgreementReceipt
from ..purchases.models import PurchaseContractVersion, PurchaseOrder, PurchaseOrderLine, ReturnRequest
from ..tasks.models import ProcurementTask
from ..tasks.mutation_guards import require_mutable
from ..shared.errors import require
from ..shared.services import find, same_ledger, signature, check_version, touch
from ..attachments.models import AttachmentLink
from ..settings.policy import option_value, match_invoice
from ..settings.timing import enter_node, finish_node
from .timing import sync as sync_task_timing
from .models import (
    ExpenseAllocation, InputInvoice, InvoiceAllocation, InvoiceReview, PayableAdjustment,
    PaymentBatch, PaymentDraft, PaymentInvoiceUsage, PaymentRequest, PaymentRequestLine,
    PaymentTransaction, PaymentTransactionLine, PurchaseExpense, SettlementCommand,
    SettlementPolicy, SupplierRefund,
)

CENT = Decimal("0.000001")


from ..shared.money import money


def now_date():
    return timezone.localdate()


@precise
def execute(ctx, ledger_id, operation_id, data, callback):
    with transaction.atomic():
        ledger = Ledger.objects.select_for_update().filter(pk=ledger_id).first()
        require(ledger is not None, "账套不存在或已停用", code="LEDGER_DISABLED", status=409)
        digest = signature({"user": ctx.user_id, "operation": str(operation_id), "data": data})
        previous = SettlementCommand.objects.filter(ledger=ledger, operation_id=operation_id).first()
        if previous:
            require(previous.signature == digest, "操作 ID 已被其他内容使用", code="IDEMPOTENCY_CONFLICT", status=409)
            return previous.result
        require(ledger.enabled, "账套已停用，不能办理业务", code="LEDGER_DISABLED", status=409)
        result = callback()
        SettlementCommand.objects.create(ledger=ledger, operation_id=operation_id, signature=digest, result=result, created_by_user_id=ctx.user_id)
        return result


def settlement_orders(ctx):
    ctx.require_settlement()
    allowed = (PurchaseOrder.objects.filter(ledger__enabled=True) if ctx.can_use_finance and not ctx.can_use_business
               else visible_purchases(ctx).filter(ledger__enabled=True))
    return allowed.exclude(status="merged").select_related("supplier_profile", "supplier_profile__supplier", "ordered_contract")


def contract_total(order):
    contract = order.ordered_contract or order.generated_contract
    return money(contract.total_amount if contract else sum((line.line_amount for line in order.lines.all()), Decimal("0")))


@precise
def qualified_amount(order):
    from .receipt_amounts import auxiliary_received_amount
    header = order.header or {}
    raw = header.get("qualifiedAmount", header.get("receivedAmount"))
    legacy = money(raw) if raw is not None else contract_total(order) if str(header.get("arrivalStatus", "")) in {"合格入库", "qualified", "stored"} else Decimal(0)
    actual = auxiliary_received_amount(order, legacy_amount=legacy)
    if actual is not None:
        return min(contract_total(order), max(Decimal("0"), money(actual)))
    if raw is not None:
        return min(contract_total(order), max(Decimal("0"), money(raw)))
    status = str(header.get("arrivalStatus", ""))
    return contract_total(order) if status in {"合格入库", "qualified", "stored"} else Decimal("0")


def policy_for(order, *, create=False):
    policy = SettlementPolicy.objects.filter(ledger_id=order.ledger_id, purchase_order=order).first()
    if policy:
        policy.purchase_order = order
        return policy
    if create:
        return SettlementPolicy.objects.create(
            ledger_id=order.ledger_id,
            purchase_order=order,
            created_by_user_id=order.created_by_user_id or "system",
        )
    return SettlementPolicy(
        ledger_id=order.ledger_id,
        purchase_order=order,
        created_by_user_id=order.created_by_user_id or "system",
    )


@precise
def summary(order, *, requests=None, policy=None):
    total = contract_total(order)
    adjustments = list(order.payable_adjustments.all())
    adjustment = sum((money(x.amount) for x in adjustments), Decimal("0"))
    net = max(Decimal("0"), total - adjustment)
    policy = policy if policy is not None else policy_for(order)
    retention = Decimal("0.000000")
    if not policy.retention_release_date or policy.retention_release_date > now_date():
        retention = (net * policy.retention_percent / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    prepay = min(net, money(policy.prepay_amount)) if policy.prepay_amount is not None else (net * policy.prepay_percent / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    after_returns = max(Decimal("0"), total - sum(
        (money(row.amount) for row in adjustments if row.kind == "return_deduction"), Decimal("0")))
    accepted = min(net, (min(after_returns, qualified_amount(order)) * net / after_returns).quantize(
        CENT, rounding=ROUND_HALF_UP)) if after_returns else Decimal("0")
    if policy.maturity_basis in {"contract","monthly"}:
        matured = net if policy.contract_due_date and policy.contract_due_date <= now_date() else prepay
    else:
        matured = max(accepted, prepay)
    matured = min(max(Decimal("0"), net - retention), matured)
    from .payment_balances import balance
    paid, reserved = balance(order=order, requests=requests)
    refunds = sum((money(x.amount) for x in order.supplier_refunds.all()), Decimal("0"))
    return {"purchaseOrderId": str(order.pk), "number": order.number, "supplierName": order.supplier_profile.supplier.name if order.supplier_profile_id else "", "total": str(total), "adjustment": str(adjustment), "netTotal": str(net), "qualified": str(accepted), "retention": str(retention), "matured": str(matured), "paid": str(paid), "reserved": str(reserved), "unpaid": str(max(Decimal("0"), net - paid)), "available": str(max(Decimal("0"), matured - paid - reserved)), "refund": str(max(Decimal("0"), paid - net - refunds)), "status": order.status, "version": str(order.row_version)}


def policy_result(policy):
    from .terms import effective_terms
    return {**effective_terms(policy.purchase_order, manual_text=policy.settlement_text), "id": str(policy.pk), "purchaseOrderId": str(policy.purchase_order_id), "prepayPercent": str(policy.prepay_percent), "prepayAmount": str(policy.prepay_amount) if policy.prepay_amount is not None else None, "retentionPercent": str(policy.retention_percent), "retentionReleaseDate": policy.retention_release_date.isoformat() if policy.retention_release_date else None, "maturityBasis": policy.maturity_basis, "contractDueDate": policy.contract_due_date.isoformat() if policy.contract_due_date else None, "settlementText": policy.settlement_text, "monthlyRule": policy.monthly_rule, "monthlyDay": policy.monthly_day, "monthlyBaseDate": policy.monthly_base_date.isoformat() if policy.monthly_base_date else None, "monthlyDays": policy.monthly_days, "note": policy.note, "version": str(policy.row_version)}


def ensure_finance(ctx):
    ctx.require_finance()


def ensure_write(ctx):
    ctx.require_business()


def order_for(ctx, pk):
    order = settlement_orders(ctx).filter(pk=pk).first()
    require(order is not None, "采购单不存在或无权访问", code="NOT_FOUND", status=404)
    return order


def expense_for(ctx, pk, *, lock=False):
    query = PurchaseExpense.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    row = query.filter(pk=pk).select_for_update() if lock else query.filter(pk=pk)
    expense = row.first()
    require(expense is not None, "费用不存在或无权访问", code="NOT_FOUND", status=404)
    return expense


def settlement_ledgers(ctx):
    from ..access.permissions import visible_tasks
    ctx.require_settlement()
    if ctx.can_read_settlement:
        return Ledger.objects.filter(enabled=True).values("pk")
    return Ledger.objects.filter(enabled=True).filter(
        Q(pk__in=settlement_orders(ctx).values("ledger_id")) |
        Q(pk__in=visible_tasks(ctx).values("ledger_id"))
    ).values("pk")


def invoice_for(ctx, pk, *, lock=False):
    query = InputInvoice.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    row = query.filter(pk=pk).select_for_update() if lock else query.filter(pk=pk)
    invoice = row.first()
    require(invoice is not None, "发票不存在或无权访问", code="NOT_FOUND", status=404)
    return invoice


def request_for(ctx, pk, *, lock=False):
    query = PaymentRequest.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    row = query.filter(pk=pk).select_for_update() if lock else query.filter(pk=pk)
    request = row.first()
    require(request is not None, "付款申请不存在或无权访问", code="NOT_FOUND", status=404)
    return request


def transaction_for(ctx, pk, *, lock=False):
    query = PaymentTransaction.objects.filter(request__in=requests_for(ctx))
    row = query.filter(pk=pk).select_for_update() if lock else query.filter(pk=pk)
    tx = row.first()
    require(tx is not None, "付款流水不存在或无权访问", code="NOT_FOUND", status=404)
    return tx


def requests_for(ctx):
    query = PaymentRequest.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    return query


def drafts_for(ctx):
    query = PaymentDraft.objects.filter(ledger_id__in=settlement_ledgers(ctx))
    return query


def draft_for(ctx, pk, *, lock=False):
    query = drafts_for(ctx)
    row = query.filter(pk=pk).select_for_update() if lock else query.filter(pk=pk)
    draft = row.first()
    require(draft is not None, "独立款项草稿不存在或无权访问", code="NOT_FOUND", status=404)
    return draft


def create_expense(ctx, data):
    ensure_write(ctx); ledger = Ledger.objects.get(pk=data["ledgerId"])
    data = dict(data)
    data["category"] = option_value(ledger.pk, "options.purchaseExpenseCategories", data["category"], allow_blank=False)
    data["paymentMethod"] = option_value(ledger.pk, "options.paymentMethods", data.get("paymentMethod", "银行转账"))
    number = data.get("number", "") or f"MJ-CGFY-{now_date():%Y%m%d}-{PurchaseExpense.objects.filter(ledger=ledger).count()+1:03d}"
    supplier = Supplier.objects.filter(pk=data.get("serviceSupplierId")).first() if data.get("serviceSupplierId") else None
    payee = Supplier.objects.filter(pk=data.get("payeeSupplierId")).first() if data.get("payeeSupplierId") else None
    from ..supplier_relations.company_scope import require_company
    for party in (supplier, payee):
        if party:
            require_company(party, ledger.pk)
    row = PurchaseExpense.objects.create(ledger=ledger, number=number, category=data["category"], service_supplier=supplier, issuer_name=data["issuerName"], payee_supplier=payee, payee_name=data["payeeName"], amount=data["amount"], registered_date=data["registeredDate"], bank_name=data.get("bankName", ""), bank_account=data.get("bankAccount", ""), settlement_text=data.get("settlementText", ""), monthly_days=data.get("monthlyDays"), payment_method=data.get("paymentMethod", "银行转账"), invoice_later=data.get("invoiceLater", False), invoice_later_reason=data.get("invoiceLaterReason", ""), invoice_due_date=data.get("invoiceDueDate"), invoice_owner_user_id=data.get("invoiceOwnerUserId", ""), note=data.get("note", ""), created_by_user_id=ctx.user_id)
    enter_node(row, "expense", ctx)
    return {"id": str(row.pk), "number": row.number, "version": str(row.row_version)}


def update_expense(ctx, expense, data):
    require_mutable(expense=expense, expense_edit=True)
    ensure_write(ctx)
    expense = PurchaseExpense.objects.select_for_update().get(pk=expense.pk)
    check_version(expense, data.get("expectedVersion"))
    require(expense.status == "registered", "费用已作废")
    from .document_edits import validate_expense_edit
    validate_expense_edit(expense, data)
    data = dict(data)
    data["category"] = option_value(expense.ledger_id, "options.purchaseExpenseCategories", data["category"], previous=expense.category, allow_blank=False)
    data["paymentMethod"] = option_value(expense.ledger_id, "options.paymentMethods", data.get("paymentMethod", "银行转账"), previous=expense.payment_method)
    amount_value = money(data["amount"])
    allocated = sum((money(row["amount"]) for row in data["allocations"]), Decimal("0")) if "allocations" in data else sum((money(row.amount) for row in expense.allocations.all()), Decimal("0"))
    require(amount_value >= allocated, "费用金额不能低于已分摊金额")
    number = data.get("number", "") or expense.number
    require(not PurchaseExpense.objects.filter(ledger=expense.ledger, number=number).exclude(pk=expense.pk).exists(), "费用编号已存在", code="DUPLICATE_NUMBER", status=409)
    require(not data.get("invoiceLater") or (data.get("invoiceDueDate") and data.get("invoiceOwnerUserId") and data.get("invoiceLaterReason", "").strip()), "先付后票必须填写原因、补票日期和责任人")
    service_supplier = Supplier.objects.filter(pk=data.get("serviceSupplierId")).first() if data.get("serviceSupplierId") else (None if "serviceSupplierId" in data else expense.service_supplier)
    payee_supplier = Supplier.objects.filter(pk=data.get("payeeSupplierId")).first() if data.get("payeeSupplierId") else (None if "payeeSupplierId" in data else expense.payee_supplier)
    from ..supplier_relations.company_scope import require_company
    for party, previous in ((service_supplier, expense.service_supplier_id), (payee_supplier, expense.payee_supplier_id)):
        if party and party.pk != previous:
            require_company(party, expense.ledger_id)
    approval_changed = any(previous != updated for previous, updated in [
        (expense.invoice_later, data.get("invoiceLater", False)),
        (expense.invoice_later_reason, data.get("invoiceLaterReason", "")),
        (expense.invoice_due_date, data.get("invoiceDueDate")),
        (expense.invoice_owner_user_id, data.get("invoiceOwnerUserId", "")),
    ])
    for key, field, value in [
        ("number", "number", number), ("category", "category", data["category"]), ("serviceSupplierId", "service_supplier", service_supplier),
        ("issuerName", "issuer_name", data["issuerName"]), ("payeeSupplierId", "payee_supplier", payee_supplier), ("payeeName", "payee_name", data["payeeName"]),
        ("amount", "amount", amount_value), ("registeredDate", "registered_date", data["registeredDate"]), ("bankName", "bank_name", data.get("bankName", "")),
        ("bankAccount", "bank_account", data.get("bankAccount", "")), ("settlementText", "settlement_text", data.get("settlementText", "")),
        ("monthlyDays", "monthly_days", data.get("monthlyDays")), ("paymentMethod", "payment_method", data.get("paymentMethod", "银行转账")),
        ("invoiceLater", "invoice_later", data.get("invoiceLater", False)), ("invoiceLaterReason", "invoice_later_reason", data.get("invoiceLaterReason", "")),
        ("invoiceDueDate", "invoice_due_date", data.get("invoiceDueDate")), ("invoiceOwnerUserId", "invoice_owner_user_id", data.get("invoiceOwnerUserId", "")),
        ("note", "note", data.get("note", "")),
    ]:
        setattr(expense, field, value)
    if approval_changed:
        expense.invoice_later_approved_at = None
        expense.invoice_later_approved_by_user_id = ""
    expense.row_version += 1
    expense.updated_by_user_id = ctx.user_id
    expense.save()
    sync_task_timing(ctx, expense, entered=("expense",))
    return {"id": str(expense.pk), "number": expense.number, "status": expense.status, "version": str(expense.row_version)}


def void_expense(ctx, expense, reason, expected_version=None):
    require_mutable(expense=expense, expense_edit=True)
    ensure_finance(ctx)
    expense = PurchaseExpense.objects.select_for_update().get(pk=expense.pk)
    check_version(expense, expected_version)
    require(expense.status == "registered", "费用已作废")
    require(reason.strip(), "作废必须填写原因")
    require(not expense.invoice_allocations.exclude(invoice__status__in=["void", "rejected"]).exists(), "费用已有有效发票，不能作废")
    require(not expense.payment_request_lines.exclude(request__status__in=["withdrawn", "returned", "cancelled"]).exists(), "费用已有付款申请，不能作废")
    require(not expense.payment_requests.exclude(status__in=["withdrawn", "returned", "cancelled"]).exists(), "费用已有付款事实，不能作废")
    expense.status = "void"
    expense.voided_at = timezone.now()
    expense.voided_by_user_id = ctx.user_id
    expense.note = f"{expense.note}\n作废原因：{reason.strip()}".strip()
    expense.row_version += 1
    expense.updated_by_user_id = ctx.user_id
    expense.save(update_fields=["status", "voided_at", "voided_by_user_id", "note", "row_version", "updated_by_user_id", "updated_at"])
    sync_task_timing(ctx, expense)
    return {"id": str(expense.pk), "status": expense.status, "version": str(expense.row_version)}


def _draft_number(ledger):
    return f"MJ-FK-DRAFT-{now_date():%Y%m%d}-{PaymentDraft.objects.filter(ledger=ledger).count()+1:03d}"


def _validate_draft_lines(lines, amount_value):
    require(lines, "独立款项草稿至少需要一条明细")
    total = sum((money(item.get("amount")) for item in lines), Decimal("0"))
    require(total == amount_value, "独立款项明细合计必须等于草稿金额")
    for item in lines:
        require(str(item.get("subject") or "").strip(), "独立款项明细必须填写事项")
        require(money(item.get("amount")) > 0, "独立款项明细金额必须大于零")


def create_draft(ctx, data):
    from .v3_payments import save_draft
    return save_draft(ctx, data)


def update_draft(ctx, draft, data):
    from .v3_payments import save_draft
    return save_draft(ctx, data, draft)


def submit_draft(ctx, draft, data):
    from .v3_payments import draft_action
    return draft_action(ctx, draft, {**data, "action": "submit"})


def cancel_draft(ctx, draft, reason=""):
    ensure_write(ctx)
    draft = PaymentDraft.objects.select_for_update().get(pk=draft.pk)
    require(draft.status == "draft", "只有草稿可以取消")
    ctx.require_business()
    draft.status = "cancelled"
    draft.cancelled_at = timezone.now()
    draft.cancelled_by_user_id = ctx.user_id
    draft.cancel_reason = reason.strip()
    draft.row_version += 1
    draft.updated_by_user_id = ctx.user_id
    draft.save(update_fields=["status", "cancelled_at", "cancelled_by_user_id", "cancel_reason", "row_version", "updated_by_user_id", "updated_at"])
    return {"id": str(draft.pk), "number": draft.number, "status": draft.status, "version": str(draft.row_version)}


def allocate_expense(ctx, data):
    from .allocation_services import allocate_expense as execute_allocation
    return execute_allocation(ctx, data)


def review_expense_invoice_later(ctx, expense, data):
    ctx.require_approve()
    require_mutable(expense=expense)
    expense = PurchaseExpense.objects.select_for_update().get(pk=expense.pk)
    check_version(expense, data.get("expectedVersion"))
    require(expense.invoice_later, "该费用未申请先付后票")
    if data.get("approved"):
        require(expense.invoice_due_date and expense.invoice_owner_user_id, "先付后票必须填写补票日期和责任人")
        expense.invoice_later_approved_at = timezone.now()
        expense.invoice_later_approved_by_user_id = ctx.user_id
    else:
        expense.invoice_later_approved_at = None
        expense.invoice_later_approved_by_user_id = ""
    expense.invoice_later_reason = data.get("reason") or expense.invoice_later_reason
    expense.row_version += 1
    expense.updated_by_user_id = ctx.user_id
    expense.save(update_fields=["invoice_later_approved_at", "invoice_later_approved_by_user_id", "invoice_later_reason", "row_version", "updated_by_user_id", "updated_at"])
    return {"id": str(expense.pk), "approved": bool(expense.invoice_later_approved_at), "version": str(expense.row_version)}


def create_invoice(ctx, data):
    ensure_write(ctx); ledger = Ledger.objects.get(pk=data["ledgerId"])
    data = match_invoice(dict(data))
    data["invoiceType"] = option_value(ledger.pk, "options.invoiceTypes", data["invoiceType"], allow_blank=False)
    from .v3_invoices import require_unique_identity
    require_unique_identity(data)
    row = InputInvoice.objects.create(ledger=ledger, invoice_number=data["invoiceNumber"], invoice_code=data.get("invoiceCode", ""), issuer_supplier_id=data.get("issuerSupplierId"), issuer_name=data["issuerName"], issuer_tax_number=data.get("issuerTaxNumber", ""), invoice_type=data["invoiceType"], invoice_date=data["invoiceDate"], purpose=data["purpose"], total_amount=data["totalAmount"], tax_rate=data.get("taxRate"), base_amount=data.get("baseAmount"), tax_amount=data.get("taxAmount"), status="pending", entry_mode=data.get("entryMode", "manual"), note=data.get("note", ""), created_by_user_id=ctx.user_id)
    enter_node(row, "invoice", ctx)
    return {"id": str(row.pk), "invoiceNumber": row.invoice_number, "status": row.status, "version": str(row.row_version)}


def update_invoice(ctx, invoice, data):
    require_mutable(invoice=invoice)
    ensure_write(ctx)
    invoice = InputInvoice.objects.select_for_update().get(pk=invoice.pk)
    check_version(invoice, data.get("expectedVersion"))
    require(invoice.status in {"pending", "rejected", "verified"}, "作废发票不能修改")
    require(not invoice.payment_usages.exclude(request__status__in=['withdrawn','returned','cancelled']).exists() and not invoice.payment_usages.exclude(evidence_snapshot={}).exists(), "已申请或已支付的发票票面不能修改；请单独调整未使用关联")
    matching_data = {**data, "ledgerId": invoice.ledger_id}
    if data.get("issuerSupplierId") == invoice.issuer_supplier_id and invoice.issuer_supplier_id:
        data = matching_data
    else:
        data = match_invoice(matching_data)
    data["invoiceType"] = option_value(invoice.ledger_id, "options.invoiceTypes", data["invoiceType"], previous=invoice.invoice_type, allow_blank=False)
    total = money(data["totalAmount"])
    allocated = sum((money(row["amount"]) for row in data["allocations"]), Decimal("0")) if "allocations" in data else sum((money(row.amount) for row in invoice.allocations.all()), Decimal("0"))
    require(total >= allocated, "发票金额不能低于已分摊金额")
    from .v3_invoices import require_unique_identity
    require_unique_identity(data, excluding=invoice.pk)
    for field, value in [
        ("invoice_number", data["invoiceNumber"]), ("invoice_code", data.get("invoiceCode", "")), ("issuer_supplier_id", data.get("issuerSupplierId")),
        ("issuer_name", data["issuerName"]), ("issuer_tax_number", data.get("issuerTaxNumber", "")), ("invoice_type", data["invoiceType"]),
        ("invoice_date", data["invoiceDate"]), ("purpose", data["purpose"]), ("total_amount", total), ("tax_rate", data.get("taxRate")),
        ("base_amount", data.get("baseAmount")), ("tax_amount", data.get("taxAmount")), ("entry_mode", data.get("entryMode", "manual")),
        ("note", data.get("note", "")),
    ]:
        setattr(invoice, field, value)
    invoice.face_version += 1
    invoice.verified_face_version = None
    invoice.status = "pending"
    invoice.row_version += 1
    invoice.updated_by_user_id = ctx.user_id
    invoice.save()
    sync_task_timing(ctx, invoice, entered=("invoice",))
    return {"id": str(invoice.pk), "invoiceNumber": invoice.invoice_number, "status": invoice.status, "version": str(invoice.row_version)}


def void_invoice(ctx, invoice, reason, expected_version=None):
    require_mutable(invoice=invoice)
    ensure_finance(ctx)
    invoice = InputInvoice.objects.select_for_update().get(pk=invoice.pk)
    check_version(invoice, expected_version)
    require(invoice.status != "void", "发票已作废")
    require(reason.strip(), "作废必须填写原因")
    require(not invoice.payment_usages.exists(), "已用于付款的发票证据不能作废")
    invoice.status = "void"
    invoice.voided_at = timezone.now()
    invoice.voided_by_user_id = ctx.user_id
    invoice.note = f"{invoice.note}\n作废原因：{reason.strip()}".strip()
    invoice.row_version += 1
    invoice.updated_by_user_id = ctx.user_id
    invoice.save(update_fields=["status", "voided_at", "voided_by_user_id", "note", "row_version", "updated_by_user_id", "updated_at"])
    sync_task_timing(ctx, invoice)
    return {"id": str(invoice.pk), "status": invoice.status, "version": str(invoice.row_version)}


def allocate_invoice(ctx, data):
    ensure_write(ctx); invoice = invoice_for(ctx, data["invoiceId"], lock=True); require(invoice.status != "void", "作废发票不能修改分摊")
    require(invoice.currency == 'CNY' and invoice.face_status == 'valid', '仅有效人民币发票可关联结算')
    check_version(invoice, data.get("expectedVersion"))
    order = PurchaseOrder.objects.filter(pk=data.get("purchaseOrderId")).first() if data.get("purchaseOrderId") else None; expense = PurchaseExpense.objects.filter(pk=data.get("expenseId")).first() if data.get("expenseId") else None
    require(bool(order) ^ bool(expense), "发票分配目标必须是采购单或费用之一")
    if order:
        same_ledger(order, invoice.ledger_id)
        require(settlement_orders(ctx).filter(pk=order.pk).exists(), "采购单不存在或无权访问", code="NOT_FOUND", status=404)
        if data.get("purchaseOrderLineId"):
            line = PurchaseOrderLine.objects.filter(pk=data["purchaseOrderLineId"], order=order).first()
            require(line is not None, "发票行不属于该采购单", code="INVALID_REFERENCE")
        if data.get("contractVersionId"):
            contract = PurchaseContractVersion.objects.filter(pk=data["contractVersionId"], order=order).first()
            require(contract is not None, "合同版本不属于该采购单", code="INVALID_REFERENCE")
    if expense:
        same_ledger(expense, invoice.ledger_id)
        require(expense_for(ctx, expense.pk).pk == expense.pk, "费用不存在或无权访问", code="NOT_FOUND", status=404)
    require_mutable(order=order, expense=expense)
    require_mutable(invoice=invoice)
    from .allocation_services import validate_invoice_match
    validate_invoice_match(invoice, order, expense, data)
    from .v3_invoices import direct_usage_amount
    used = sum((money(a.amount) for a in invoice.allocations.all()), Decimal("0")) + direct_usage_amount(invoice)
    amount_value = money(data["amount"])
    require(used + amount_value <= money(invoice.total_amount), "发票分配超过票面金额")
    row = InvoiceAllocation.objects.create(ledger_id=invoice.ledger_id, invoice=invoice, purchase_order=order, purchase_order_line_id=data.get("purchaseOrderLineId"), contract_version_id=data.get("contractVersionId"), expense=expense, amount=amount_value, matched_by_user_id=ctx.user_id, created_by_user_id=ctx.user_id)
    invoice.row_version += 1
    invoice.updated_by_user_id = ctx.user_id
    invoice.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    sync_task_timing(ctx, invoice, entered=("invoice",))
    return {"id": str(row.pk), "invoiceId": str(invoice.pk), "amount": str(row.amount), "version": str(invoice.row_version)}


def review_invoice(ctx, invoice, data):
    from .v3_invoices import review
    return review(ctx, invoice, data)


def _invoice_usage_amount(allocation):
    return sum((money(row.amount) for row in allocation.payment_usages.exclude(request__status__in=["withdrawn", "returned", "cancelled"])), Decimal("0"))


def _validate_invoice_usages(ctx, data, request, lines, *, append=False):
    from ..shared.serializers import record
    usages = data.get("invoiceUsages") or []
    if not usages:
        return
    line_by_no = {line.line_no: line for line in lines}
    for usage in usages:
        allocation_id = usage.get("invoiceAllocationId") or usage.get("allocationId")
        if usage.get('invoiceId'):
            require(request.kind=='non_order','只有独立款项可直接引用票据；业务付款须引用正式来源关联')
            invoice=invoice_for(ctx,usage['invoiceId'],lock=True)
            same_ledger(invoice, request.ledger_id)
            require(invoice.status not in ('void','rejected') and invoice.face_status=='valid' and invoice.currency=='CNY','发票不可用于结算')
            require(invoice.issuer_name==request.payee_name,'发票销售方与收款主体不一致')
            require(AttachmentLink.objects.filter(object_type='invoice',object_id=invoice.pk).exists(),'请上传发票原件')
            line=line_by_no.get(usage.get('requestLineNo',1));require(line is not None,'申请行不存在')
            used=sum((x.amount for x in invoice.payment_usages.filter(invoice_allocation__isnull=True).exclude(request__status__in=['withdrawn','returned','cancelled'])),Decimal(0))
            allocated=sum((x.amount for x in invoice.allocations.all()),Decimal(0));value=money(usage['amount'])
            require(value<=invoice.total_amount-allocated-used,'独立发票证据余量不足')
            require(value+sum((x.amount for x in line.invoice_usages.all()),Decimal(0))<=line.amount,'发票证据超过申请行')
            PaymentInvoiceUsage.objects.create(ledger_id=request.ledger_id,request=request,request_line=line,invoice=invoice,amount=value,provided_by_user_id=ctx.user_id,created_by_user_id=ctx.user_id)
            continue
        require(allocation_id, "发票分摊引用不能为空")
        allocation = InvoiceAllocation.objects.select_for_update().filter(pk=allocation_id, ledger=request.ledger_id).first()
        require(allocation is not None, "发票分摊不存在或账套不一致", code="NOT_FOUND", status=404)
        require(allocation.invoice.status not in {"void", "rejected"}, "发票已作废或退回")
        require(allocation.invoice.currency == "CNY" and allocation.invoice.face_status == "valid", "只允许有效人民币发票作为结算证据")
        require(AttachmentLink.objects.filter(object_type="invoice", object_id=allocation.invoice_id).exists(), "申请须附发票原件")
        line_no = int(usage.get("requestLineNo") or usage.get("lineNo") or 1)
        line = line_by_no.get(line_no)
        require(line is not None, "发票证据未关联有效申请行")
        if line.purchase_order_id:
            require(allocation.purchase_order_id == line.purchase_order_id, "发票分摊与申请采购单不一致")
        if line.expense_id:
            require(allocation.expense_id == line.expense_id, "发票分摊与申请费用不一致")
        if line.employee_advance_id:
            advance = line.employee_advance
            require(allocation.purchase_order_id == advance.purchase_order_id and allocation.expense_id == advance.expense_id,
                    "报销发票必须属于该员工垫付的正式来源")
        require(line.purchase_order_id or line.expense_id or line.employee_advance_id,
                "独立款项须直接引用未分配的发票证据")
        amount_value = money(usage.get("amount"))
        require(amount_value > 0, "发票证据金额必须大于零")
        require(amount_value <= money(allocation.amount) - _invoice_usage_amount(allocation), "发票证据额度不足")
        require(amount_value <= money(line.amount), "发票证据金额超过申请行")
        current_evidence=sum((row.amount for row in line.invoice_usages.all()),Decimal('0'))
        require(current_evidence+amount_value<=line.amount,'申请行累计发票证据超过申请金额')
        existing = request.invoice_usages.filter(request_line=line, invoice_allocation=allocation).first() if append else None
        if existing:
            existing.amount += amount_value
            existing.row_version += 1
            existing.updated_by_user_id = ctx.user_id
            existing.save(update_fields=["amount", "row_version", "updated_by_user_id", "updated_at"])
        else:
            PaymentInvoiceUsage.objects.create(ledger_id=request.ledger_id, request=request, request_line=line, invoice=allocation.invoice, invoice_allocation=allocation, association_snapshot=record(allocation), amount=amount_value, provided_by_user_id=ctx.user_id, created_by_user_id=ctx.user_id)


def expense_available(expense):
    from .payment_balances import balance
    paid, reserved = balance(expense=expense)
    return max(Decimal("0"), money(expense.amount) - paid - reserved)


def require_request_evidence(request):
    # Keep invoice protection for stored historical staged applications.
    if request.kind not in {"goods", "expense"} or request.scenario not in {"payable", "staged"}:
        return
    if request.invoice_required_later:
        require(request.invoice_due_date and request.invoice_owner_user_id, "先付后票资料不完整")
        return
    used = sum((money(row.amount) for row in request.invoice_usages.all()), Decimal("0"))
    require(used >= money(request.amount), "应付申请缺少足额已核验发票证据", code="INVOICE_EVIDENCE_REQUIRED")


def create_request(ctx, data):
    from .v3_payments import create
    return create(ctx, data)


def transition_request(ctx, request, data):
    from .v3_payments import transition
    return transition(ctx, request, data)


def _request_paid(request):
    return sum((money(tx.amount) for tx in request.transactions.filter(is_void=False)), Decimal("0"))


def _recalculate_request_status(request):
    paid = _request_paid(request)
    if paid >= money(request.amount):
        return "done"
    return "partial" if paid > 0 else "running"


def register_transaction(ctx, request, data, *, replaces=None):
    require_mutable(request=request)
    ensure_finance(ctx)
    from .v3_payments import require_v3
    require_v3(data)
    request = PaymentRequest.objects.select_for_update().get(pk=request.pk); require(request.status in {"running", "partial"}, "只有已受理申请可以登记付款")
    require(str(data.get('feedbackSource', '')).strip(), '请填写财务反馈来源（如财务系统、邮件或凭证交接）')
    check_version(request, data.get("expectedVersion"))
    from .models import SettlementAccount
    accounts = {}
    for key, kind in (("payerAccountId", "bank"), ("cashAccountId", "cash")):
        account = SettlementAccount.objects.select_for_update().filter(pk=data.get(key), kind=kind, enabled=True).filter(Q(ledger__isnull=True)|Q(ledger_id=request.ledger_id)).first()
        require(account is not None, "请先维护并选择当前账套的付款银行及现金类科目", code="PAYER_ACCOUNT_REQUIRED")
        accounts[key] = account
    data = dict(data)
    data["paymentMethod"] = option_value(request.ledger_id, "options.paymentMethods", data["paymentMethod"], allow_blank=False)
    from .payability import require_payable
    require_payable(request)
    paid = _request_paid(request); amount_value = money(data["amount"]); require(amount_value <= money(request.amount) - paid, "实际付款超过申请剩余金额")
    require(data["paymentDate"] <= now_date(), "付款日期不能晚于今天")
    number = f"MJ-SJFK-{now_date():%Y%m%d}-{PaymentTransaction.objects.filter(ledger=request.ledger).count()+1:03d}"
    require(not PaymentTransaction.objects.filter(ledger=request.ledger, bank_voucher=data["bankVoucher"], is_void=False).exists(), "银行凭证号已登记", code="DUPLICATE_VOUCHER", status=409)
    tx = PaymentTransaction.objects.create(ledger=request.ledger, number=number, request=request, amount=amount_value, payment_date=data["paymentDate"], payment_method=data["paymentMethod"], bank_voucher=data["bankVoucher"], payee_name=request.payee_name, bank_name=request.bank_name, bank_account=request.bank_account, note=data.get("note", ""), registered_by_user_id=ctx.user_id, replaces_transaction=replaces, created_by_user_id=ctx.user_id)
    from ..shared.serializers import record
    tx.payer_account = accounts['payerAccountId']; tx.cash_account = accounts['cashAccountId']
    tx.feedback_source = data['feedbackSource'].strip()
    tx.payer_snapshot = {key:record(value) for key,value in accounts.items()}
    tx.save(update_fields=['payer_account','cash_account','payer_snapshot','feedback_source'])
    lines = list(request.lines.order_by("line_no"))
    requested_lines = data.get("lines") or []
    allocations = []
    if requested_lines:
        for item in requested_lines:
            line = next((row for row in lines if str(row.pk) == str(item.get("requestLineId")) or str(row.line_no) == str(item.get("lineNo"))), None)
            require(line is not None, "付款明细未关联有效申请行")
            allocations.append((line, money(item.get("amount"))))
    else:
        from .v3_payments import split_cents
        weights = [(line.pk, max(Decimal("0"), line.amount-sum((x.amount for x in line.transaction_lines.filter(transaction__is_void=False)), Decimal("0")))) for line in lines]
        shares = split_cents(amount_value, weights)
        allocations = [(line, shares[line.pk]) for line in lines if shares[line.pk] > 0]
    require(sum((item[1] for item in allocations), Decimal("0")) == amount_value, "付款明细合计必须等于付款金额")
    require(len({line.pk for line, value in allocations}) == len(allocations), "付款明细重复")
    for line, line_amount in allocations:
        require(line_amount > 0, "付款明细金额必须大于零")
        already = sum((money(x.amount) for x in line.transaction_lines.filter(transaction__is_void=False)), Decimal("0"))
        require(line_amount <= money(line.amount) - already, "付款明细超过申请行剩余金额")
        PaymentTransactionLine.objects.create(ledger_id=request.ledger_id, transaction=tx, request=request, request_line=line, amount=line_amount, created_by_user_id=ctx.user_id)
    request.status = _recalculate_request_status(request); request.row_version += 1; request.updated_by_user_id = ctx.user_id; request.save(update_fields=["status", "row_version", "updated_by_user_id", "updated_at"])
    if request.flow_version == 3:
        from .v3_invoices import freeze_paid_evidence
        freeze_paid_evidence(request,tx)
    if request.status == "done":
        finish_node(request, "payment")
    sync_task_timing(ctx, request, entered=("payment",))
    return {"id": str(tx.pk), "number": tx.number, "amount": str(tx.amount), "requestStatus": request.status, "version": str(tx.row_version)}


def correct_transaction(ctx, tx, data):
    require_mutable(request=tx.request)
    ensure_finance(ctx); tx = PaymentTransaction.objects.select_for_update().get(pk=tx.pk); require(not tx.is_void, "流水已更正");
    check_version(tx, data.get("expectedVersion"))
    require(str(data["replacesTransactionId"]) == str(tx.pk), "更正目标不匹配")
    tx.is_void = True; tx.corrected_at = timezone.now(); tx.correction_reason = data["correctionReason"]; tx.updated_by_user_id = ctx.user_id; tx.row_version += 1; tx.save()
    tx.request.row_version += 1; tx.request.updated_by_user_id = ctx.user_id; tx.request.status = "running"; tx.request.save(update_fields=["row_version", "updated_by_user_id", "status", "updated_at"])
    return register_transaction(ctx, tx.request, {**data, "expectedVersion": tx.request.row_version, "note": data.get("correctionReason", "")}, replaces=tx)


def add_adjustment(ctx, data):
    ensure_finance(ctx)
    order = order_for(ctx, data["purchaseOrderId"])
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    require_mutable(order=order)
    check_version(order, data.get("expectedVersion"))
    amount_value = money(data["amount"])
    require(not PayableAdjustment.objects.filter(ledger_id=order.ledger_id, reference=data["reference"]).exists(),
            "该扣减依据已登记，请勿重复扣减", code="DUPLICATE_REFERENCE", status=409)
    receipt = None
    if data["kind"] == "agreement_credit":
        require(data.get("agreementReceiptId"), "合作约定抵扣必须引用兑现凭据")
        receipt = AgreementReceipt.objects.select_for_update().select_related("agreement").filter(pk=data["agreementReceiptId"]).first()
        require(receipt is not None, "合作约定兑现凭据不存在", code="INVALID_REFERENCE")
        require(order.supplier_profile_id is not None, "采购单缺少供应商，不能使用合作约定抵扣", code="INVALID_REFERENCE")
        require(receipt.agreement.supplier_id == order.supplier_profile.supplier_id, "合作约定兑现凭据与采购供应商不一致", code="INVALID_REFERENCE")
        require(receipt.agreement.status in {"fulfilled", "closed"}, "合作约定尚未兑现", code="INVALID_REFERENCE")
        require(receipt.amount > 0 and amount_value <= money(receipt.amount), "抵扣金额超过兑现凭据金额")
        require(not PayableAdjustment.objects.filter(agreement_receipt_id=str(receipt.pk)).exists(), "兑现凭据已用于抵扣", code="DUPLICATE_REFERENCE", status=409)
    if data["kind"] == "return_deduction":
        require(data.get("returnRequestId"), "退货扣减必须引用退货申请")
        return_row = ReturnRequest.objects.filter(pk=data["returnRequestId"], order=order, status="completed").first()
        require(return_row is not None, "退货申请尚未完成或不属于该采购单", code="INVALID_REFERENCE")
    used = sum((money(x.amount) for x in order.payable_adjustments.all()), Decimal("0")); require(used + amount_value <= contract_total(order), "累计扣减不能超过采购金额")
    row = PayableAdjustment.objects.create(ledger_id=order.ledger_id, purchase_order=order, kind=data["kind"], return_request_id=data.get("returnRequestId"), agreement_receipt_id=str(receipt.pk) if receipt else data.get("agreementReceiptId", ""), amount=amount_value, reference=data["reference"], reason=data["reason"], red_invoice_due_date=data.get("redInvoiceDueDate"), red_invoice_reference=data.get("redInvoiceReference", ""), confirmed_by_user_id=ctx.user_id, created_by_user_id=ctx.user_id)
    order.row_version += 1
    order.updated_by_user_id = ctx.user_id
    order.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    sync_task_timing(ctx, order)
    return {"id": str(row.pk), "amount": str(row.amount), "version": str(order.row_version)}


def receive_refund(ctx, data):
    ensure_finance(ctx)
    order = order_for(ctx, data["purchaseOrderId"])
    order = PurchaseOrder.objects.select_for_update().get(pk=order.pk)
    require_mutable(order=order)
    check_version(order, data.get("expectedVersion"))
    current = summary(order); amount_value = money(data["amount"]); require(amount_value <= money(current["refund"]), "退款金额超过当前应收退款余额"); require(data["receivedDate"] <= now_date(), "到账日期不能晚于今天")
    require(not SupplierRefund.objects.filter(ledger_id=order.ledger_id, bank_reference=data["bankReference"]).exists(),
            "该退款银行凭证已登记", code="DUPLICATE_VOUCHER", status=409)
    row = SupplierRefund.objects.create(ledger_id=order.ledger_id, purchase_order=order, amount=amount_value, received_date=data["receivedDate"], bank_reference=data["bankReference"], received_by_user_id=ctx.user_id, note=data.get("note", ""), created_by_user_id=ctx.user_id)
    order.row_version += 1
    order.updated_by_user_id = ctx.user_id
    order.save(update_fields=["row_version", "updated_by_user_id", "updated_at"])
    sync_task_timing(ctx, order)
    return {"id": str(row.pk), "amount": str(row.amount), "version": str(order.row_version)}
