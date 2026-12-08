from django.db import models
from django.db.models import Q

from ..shared.models import LedgerRecord, amount, ref


class SettlementPolicy(LedgerRecord):
    monthly_rule = models.CharField(max_length=24, default="month_end_days")
    monthly_day = models.PositiveSmallIntegerField(null=True)
    monthly_base_date = models.DateField(null=True)
    purchase_order = ref("PurchaseOrder", related_name="settlement_policies")
    prepay_amount = amount(null=True)
    terms_confirmed_at = models.DateTimeField(null=True)
    terms_suggestion = models.JSONField(default=dict)
    prepay_percent = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    retention_percent = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    retention_release_date = models.DateField(null=True)
    maturity_basis = models.CharField(max_length=16, choices=[("accepted", "合格入库"), ("contract", "合同到期"), ("monthly", "月结")], default="accepted")
    contract_due_date = models.DateField(null=True)
    settlement_text = models.TextField(blank=True, default="")
    monthly_days = models.PositiveIntegerField(null=True)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "settlement_policies"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "purchase_order"], name="settlement_policy_order_unique"),
            models.CheckConstraint(condition=Q(prepay_percent__gte=0) & Q(retention_percent__gte=0) & Q(prepay_percent__lte=100) & Q(retention_percent__lte=100), name="settlement_policy_percent_valid"),
            models.CheckConstraint(condition=Q(maturity_basis="accepted") | Q(contract_due_date__isnull=False), name="settlement_policy_due_valid"),
        ]


class PurchaseExpense(LedgerRecord):
    invoice_registration_status = models.CharField(max_length=16, default='unreceived', choices=[('unreceived', '未收票'), ('partial', '部分收票'), ('received', '已收票'), ('unneeded', '无需发票')])
    planned_date_manual = models.BooleanField(default=False)
    settlement_mode = models.CharField(max_length=16, default="immediate")
    monthly_rule = models.CharField(max_length=24, default="month_end_days")
    monthly_day = models.PositiveSmallIntegerField(null=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    occurred_date = models.DateField(null=True)
    funding_method = models.CharField(max_length=32, default="company")
    batch_name = models.CharField(max_length=100, blank=True, default="")
    settlement_period = models.CharField(max_length=32, blank=True, default="")
    planned_date = models.DateField(null=True)
    include_in_cost = models.BooleanField(default=True)
    cost_version = models.PositiveIntegerField(default=0)
    number = models.CharField(max_length=100)
    category = models.CharField(max_length=100)
    service_supplier = ref("Supplier", null=True, related_name="service_expenses")
    issuer_name = models.CharField(max_length=255)
    payee_supplier = ref("Supplier", null=True, related_name="payee_expenses")
    payee_name = models.CharField(max_length=255)
    amount = amount()
    registered_date = models.DateField()
    status = models.CharField(max_length=16, choices=[("registered", "已登记"), ("void", "已作废")], default="registered")
    bank_name = models.CharField(max_length=255, blank=True, default="")
    bank_account = models.CharField(max_length=160, blank=True, default="")
    settlement_text = models.TextField(blank=True, default="")
    monthly_days = models.PositiveIntegerField(null=True)
    payment_method = models.CharField(max_length=100, blank=True, default="银行转账")
    invoice_later = models.BooleanField(default=False)
    invoice_later_reason = models.TextField(blank=True, default="")
    invoice_due_date = models.DateField(null=True)
    invoice_owner_user_id = models.CharField(max_length=64, blank=True, default="")
    invoice_later_approved_at = models.DateTimeField(null=True)
    invoice_later_approved_by_user_id = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    voided_at = models.DateTimeField(null=True)
    voided_by_user_id = models.CharField(max_length=64, blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_expenses"
        indexes = [models.Index(fields=['-created_at', 'id'], name='expense_v3_page_idx')]
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "number"], name="purchase_expense_number_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="purchase_expense_amount_positive")]


class ExpenseAllocation(LedgerRecord):
    expense = ref("PurchaseExpense", related_name="allocations")
    purchase_order = ref("PurchaseOrder", null=True, related_name="expense_allocations")
    task = ref("ProcurementTask", null=True, related_name="expense_allocations")
    amount = amount()
    allocated_at = models.DateTimeField(auto_now_add=True)
    allocated_by_user_id = models.CharField(max_length=64)

    class Meta(LedgerRecord.Meta):
        db_table = "expense_allocations"
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=(Q(purchase_order__isnull=False) & Q(task__isnull=True)) | (Q(purchase_order__isnull=True) & Q(task__isnull=False)), name="expense_allocation_target_one"), models.CheckConstraint(condition=Q(amount__gt=0), name="expense_allocation_amount_positive")]


class InputInvoice(LedgerRecord):
    business_category = models.CharField(max_length=16, default="purchase", choices=[("purchase", "采购"), ("outsource", "委外"), ("expense", "辅费"), ("other", "其他进项")])
    buyer_name = models.CharField(max_length=255, blank=True, default="")
    buyer_tax_number = models.CharField(max_length=80, blank=True, default="")
    currency = models.CharField(max_length=3, default="CNY")
    uppercase_amount = models.CharField(max_length=255, blank=True, default="")
    issuer_person = models.CharField(max_length=100, blank=True, default="")
    face_status = models.CharField(max_length=16, default="valid")
    face_version = models.PositiveBigIntegerField(default=1)
    allocation_version = models.PositiveBigIntegerField(default=1)
    verified_face_version = models.PositiveBigIntegerField(null=True)
    original_sha256 = models.CharField(max_length=64, blank=True, default="", db_index=True)
    invoice_number = models.CharField(max_length=100)
    invoice_code = models.CharField(max_length=100, blank=True, default="")
    issuer_supplier = ref("Supplier", null=True, related_name="input_invoices")
    issuer_name = models.CharField(max_length=255)
    issuer_tax_number = models.CharField(max_length=80, blank=True, default="")
    invoice_type = models.CharField(max_length=100)
    invoice_date = models.DateField()
    purpose = models.CharField(max_length=16, choices=[("goods", "货款"), ("expense", "辅费"), ("mixed", "混合")])
    total_amount = amount()
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True)
    base_amount = amount(null=True)
    tax_amount = amount(null=True)
    status = models.CharField(max_length=16, choices=[("draft", "草稿"), ("pending", "待核验"), ("verified", "已核验"), ("rejected", "退回"), ("void", "作废")], default="draft")
    entry_mode = models.CharField(max_length=16, choices=[("manual", "手工"), ("upload", "上传")], default="manual")
    note = models.TextField(blank=True, default="")
    voided_at = models.DateTimeField(null=True)
    voided_by_user_id = models.CharField(max_length=64, blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "input_invoices"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(condition=Q(total_amount__gt=0), name="input_invoice_amount_positive"),
            models.UniqueConstraint(fields=['issuer_name', 'invoice_number'], condition=~Q(status='void'), name='invoice_active_identity_unique'),
            models.UniqueConstraint(fields=['issuer_tax_number', 'invoice_number'], condition=~Q(status='void') & ~Q(issuer_tax_number=''), name='invoice_active_tax_unique'),
        ]
        indexes = [models.Index(fields=["ledger", "invoice_number"], name="input_invoice_number_idx"),
                   models.Index(fields=['-created_at', 'id'], name='invoice_v3_page_idx')]


class InvoiceAllocation(LedgerRecord):
    invoice = ref("InputInvoice", related_name="allocations")
    purchase_order = ref("PurchaseOrder", null=True, related_name="invoice_allocations")
    purchase_order_line = ref("PurchaseOrderLine", null=True, related_name="invoice_line_allocations")
    contract_version = ref("PurchaseContractVersion", null=True, related_name="invoice_allocations")
    expense = ref("PurchaseExpense", null=True, related_name="invoice_allocations")
    amount = amount()
    matched_at = models.DateTimeField(auto_now_add=True)
    matched_by_user_id = models.CharField(max_length=64)

    class Meta(LedgerRecord.Meta):
        db_table = "invoice_allocations"
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=((Q(purchase_order__isnull=False) & Q(expense__isnull=True)) | (Q(purchase_order__isnull=True) & Q(purchase_order_line__isnull=True) & Q(expense__isnull=False))), name="invoice_allocation_target_one"), models.CheckConstraint(condition=Q(amount__gt=0), name="invoice_allocation_amount_positive")]


class InvoiceReview(LedgerRecord):
    invoice = ref("InputInvoice", related_name="reviews")
    result = models.CharField(max_length=16, choices=[("verified", "已核验"), ("rejected", "退回")])
    reason = models.TextField(blank=True, default="")
    reviewed_at = models.DateTimeField(auto_now_add=True)
    reviewed_by_user_id = models.CharField(max_length=64)
    invoice_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "invoice_reviews"


class PaymentBatch(LedgerRecord):
    number = models.CharField(max_length=100)
    submitted_at = models.DateTimeField(auto_now_add=True)
    submitted_by_user_id = models.CharField(max_length=64)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "payment_batches"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "number"], name="payment_batch_number_unique")]


class PaymentDraft(LedgerRecord):
    flow_version = models.PositiveSmallIntegerField(default=1)
    kind = models.CharField(max_length=16, default="non_order")
    payload = models.JSONField(default=dict)
    """独立款项的持久化草稿；只有显式提交后才创建付款申请。"""

    number = models.CharField(max_length=100)
    supplier_id = models.CharField(max_length=128, blank=True, default="")
    supplier_name = models.CharField(max_length=255)
    payee_name = models.CharField(max_length=255)
    bank_name = models.CharField(max_length=255, blank=True, default="")
    bank_account = models.CharField(max_length=160)
    amount = amount()
    status = models.CharField(max_length=16, choices=[("draft", "草稿"), ("submitted", "已提交"), ("cancelled", "已取消")], default="draft")
    expected_payment_date = models.DateField()
    payment_method = models.CharField(max_length=100)
    settlement_text = models.TextField(blank=True, default="")
    monthly_days = models.PositiveIntegerField(null=True)
    requester_user_id = models.CharField(max_length=64)
    note = models.TextField(blank=True, default="")
    invoice_required_later = models.BooleanField(default=False)
    invoice_due_date = models.DateField(null=True)
    invoice_owner_user_id = models.CharField(max_length=64, blank=True, default="")
    lines_snapshot = models.JSONField(default=list)
    submitted_request = ref("PaymentRequest", null=True, related_name="source_drafts")
    cancelled_at = models.DateTimeField(null=True)
    cancelled_by_user_id = models.CharField(max_length=64, blank=True, default="")
    cancel_reason = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "payment_drafts"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "number"], name="payment_draft_number_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_draft_amount_positive"),
            models.CheckConstraint(condition=Q(invoice_required_later=False) | (Q(invoice_due_date__isnull=False) & ~Q(invoice_owner_user_id="")), name="payment_draft_invoice_later_complete"),
        ]


class PaymentRequest(LedgerRecord):
    payment_form_version = models.PositiveSmallIntegerField(default=0)
    suggested_cash_account = ref("SettlementAccount", null=True, related_name="suggested_payment_requests")
    submission_materials = models.JSONField(default=dict)
    flow_version = models.PositiveSmallIntegerField(default=1)
    document_type = models.CharField(max_length=16, default="payment")
    document_date = models.DateField(null=True)
    accounting_unit = models.CharField(max_length=255, blank=True, default="")
    accounting_subject = models.CharField(max_length=64, blank=True, default="")
    project = models.CharField(max_length=255, blank=True, default="")
    purpose = models.TextField(blank=True, default="")
    currency = models.CharField(max_length=3, default="CNY")
    exchange_type = models.CharField(max_length=32, default="固定汇率")
    exchange_rate = models.DecimalField(max_digits=18, decimal_places=8, default=1)
    supervisor_user_id = models.CharField(max_length=64, blank=True, default="")
    supervisor_approved_at = models.DateTimeField(null=True)
    invoice_later_reason = models.TextField(blank=True, default="")
    invoice_later_confirmed_at = models.DateTimeField(null=True)
    invoice_later_confirmed_by = models.CharField(max_length=64, blank=True, default="")
    number = models.CharField(max_length=100)
    batch = ref("PaymentBatch", null=True, related_name="requests")
    resubmission_of = ref("PaymentRequest", null=True, related_name="resubmissions")
    kind = models.CharField(max_length=16, choices=[("goods", "货款"), ("expense", "辅费"), ("non_order", "独立款项"), ("reimbursement", "垫付报销")])
    # staged/installment are retained only to read and process historical applications.
    scenario = models.CharField(max_length=16, choices=[("prepay", "预付"), ("payable", "应付"), ("staged", "分期")], null=True)
    installment = models.CharField(max_length=16, blank=True, default="")
    purchase_order = ref("PurchaseOrder", null=True, related_name="payment_requests")
    expense = ref("PurchaseExpense", null=True, related_name="payment_requests")
    supplier_id = models.CharField(max_length=128, blank=True, default="")
    supplier_name = models.CharField(max_length=255)
    payee_name = models.CharField(max_length=255)
    bank_name = models.CharField(max_length=255, blank=True, default="")
    bank_account = models.CharField(max_length=160)
    amount = amount()
    status = models.CharField(max_length=16, choices=[("supervisor", "待主管审核"), ("pool", "待财务核对"), ("running", "财务已受理"), ("partial", "部分付款"), ("done", "已付清"), ("withdrawn", "已撤回"), ("returned", "财务退回"), ("cancelled", "已取消")], default="pool")
    requested_date = models.DateField()
    expected_payment_date = models.DateField()
    payment_method = models.CharField(max_length=100)
    settlement_text = models.TextField(blank=True, default="")
    monthly_days = models.PositiveIntegerField(null=True)
    requester_user_id = models.CharField(max_length=64)
    note = models.TextField(blank=True, default="")
    invoice_required_later = models.BooleanField(default=False)
    invoice_due_date = models.DateField(null=True)
    invoice_owner_user_id = models.CharField(max_length=64, blank=True, default="")
    accepted_at = models.DateTimeField(null=True)
    accepted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    returned_at = models.DateTimeField(null=True)
    return_reason = models.TextField(blank=True, default="")
    withdrawn_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "payment_requests"
        indexes = [models.Index(fields=['-created_at', 'id'], name='payment_v3_page_idx')]
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "number"], name="payment_request_number_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="payment_request_amount_positive")]


class PaymentRequestLine(LedgerRecord):
    task_product = ref("TaskProduct", null=True, related_name="settlement_lines")
    purchase_allocation = ref("PurchaseAllocation", null=True, related_name="settlement_lines")
    employee_advance = ref("EmployeeAdvance", null=True, related_name="reimbursement_lines")
    settlement_quantity = models.DecimalField(max_digits=22, decimal_places=6, null=True)
    discount = amount(default=0)
    current_account = models.CharField(max_length=64, blank=True, default="")
    request = ref("PaymentRequest", related_name="lines")
    line_no = models.PositiveIntegerField()
    purchase_order = ref("PurchaseOrder", null=True, related_name="payment_request_lines")
    expense = ref("PurchaseExpense", null=True, related_name="payment_request_lines")
    expense_allocation = ref("ExpenseAllocation", null=True, related_name="payment_request_lines")
    non_order_subject = models.CharField(max_length=255, blank=True, default="")
    contract_version = ref("PurchaseContractVersion", null=True, related_name="payment_request_lines")
    amount = amount()
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "payment_request_lines"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["request", "line_no"], name="payment_request_line_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="payment_request_line_amount_positive")]


class PaymentInvoiceUsage(LedgerRecord):
    association_snapshot = models.JSONField(default=dict)
    request = ref("PaymentRequest", related_name="invoice_usages")
    request_line = ref("PaymentRequestLine", related_name="invoice_usages")
    invoice = ref("InputInvoice", related_name="payment_usages")
    invoice_allocation = ref("InvoiceAllocation", null=True, related_name="payment_usages")
    amount = amount()
    evidence_snapshot = models.JSONField(default=dict)
    provided_at = models.DateTimeField(auto_now_add=True)
    provided_by_user_id = models.CharField(max_length=64)

    class Meta(LedgerRecord.Meta):
        db_table = "payment_invoice_usages"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["request_line", "invoice_allocation"], name="payment_invoice_usage_unique")]


class PaymentTransaction(LedgerRecord):
    feedback_source = models.CharField(max_length=255, blank=True, default="")
    payer_account = ref("SettlementAccount", null=True, related_name="bank_transactions")
    cash_account = ref("SettlementAccount", null=True, related_name="cash_transactions")
    payer_snapshot = models.JSONField(default=dict)
    number = models.CharField(max_length=100)
    request = ref("PaymentRequest", related_name="transactions")
    amount = amount()
    payment_date = models.DateField()
    payment_method = models.CharField(max_length=100)
    bank_voucher = models.CharField(max_length=160)
    payee_name = models.CharField(max_length=255)
    bank_name = models.CharField(max_length=255, blank=True, default="")
    bank_account = models.CharField(max_length=160)
    note = models.TextField(blank=True, default="")
    registered_at = models.DateTimeField(auto_now_add=True)
    registered_by_user_id = models.CharField(max_length=64)
    is_void = models.BooleanField(default=False)
    replaces_transaction = ref("PaymentTransaction", null=True, related_name="replacements")
    corrected_at = models.DateTimeField(null=True)
    correction_reason = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "payment_transactions"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "number"], name="payment_transaction_number_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="payment_transaction_amount_positive")]
        indexes = [models.Index(fields=["ledger", "bank_voucher"], name="pay_tx_voucher_idx")]


class PaymentTransactionLine(LedgerRecord):
    transaction = ref("PaymentTransaction", related_name="lines")
    request = ref("PaymentRequest", related_name="transaction_lines")
    request_line = ref("PaymentRequestLine", related_name="transaction_lines")
    amount = amount()

    class Meta(LedgerRecord.Meta):
        db_table = "payment_transaction_lines"
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=Q(amount__gt=0), name="payment_transaction_line_amount_positive")]


class PayableAdjustment(LedgerRecord):
    purchase_order = ref("PurchaseOrder", related_name="payable_adjustments")
    kind = models.CharField(max_length=32)
    return_request = ref("ReturnRequest", null=True, related_name="payable_adjustments")
    agreement_receipt_id = models.CharField(max_length=128, blank=True, default="")
    amount = amount()
    reference = models.CharField(max_length=160)
    reason = models.TextField()
    red_invoice_due_date = models.DateField(null=True)
    red_invoice_reference = models.CharField(max_length=160, blank=True, default="")
    red_invoice_recorded_by_user_id = models.CharField(max_length=64, blank=True, default="")
    confirmed_at = models.DateTimeField(auto_now_add=True)
    confirmed_by_user_id = models.CharField(max_length=64)

    class Meta(LedgerRecord.Meta):
        db_table = "payable_adjustments"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "reference"], name="payable_adjustment_reference_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="payable_adjustment_amount_positive")]


class SupplierRefund(LedgerRecord):
    purchase_order = ref("PurchaseOrder", related_name="supplier_refunds")
    amount = amount()
    received_date = models.DateField()
    bank_reference = models.CharField(max_length=160)
    received_at = models.DateTimeField(auto_now_add=True)
    received_by_user_id = models.CharField(max_length=64)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_refunds"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "bank_reference"], name="supplier_refund_bank_reference_unique"), models.CheckConstraint(condition=Q(amount__gt=0), name="supplier_refund_amount_positive")]


class SettlementCommand(LedgerRecord):
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=128)
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "settlement_commands"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "operation_id"], name="settlement_command_operation_unique")]


from .v3_models import *  # noqa: E402,F403
