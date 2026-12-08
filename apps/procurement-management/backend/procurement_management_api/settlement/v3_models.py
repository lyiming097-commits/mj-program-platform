"""Additive settlement V3 facts. Financial facts and cost projections stay separate."""
from django.db import models
from django.db.models import Q
from ..shared.models import Record, LedgerRecord, ref, amount, quantity as quantity_field


class SettlementAccount(Record):
    ledger = ref('Ledger', null=True)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=[('current', '往来科目'), ('cash', '现金科目'), ('bank', '付款银行')])
    enabled = models.BooleanField(default=True)
    details = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = 'settlement_accounts'


class ExpenseCostRule(Record):
    category = models.CharField(max_length=100, unique=True)
    method = models.CharField(max_length=16, choices=[(x, x) for x in ('amount', 'quantity', 'weight', 'volume', 'price', 'manual', 'equal')])
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = 'expense_cost_rules'


class PaymentApproval(LedgerRecord):
    request = ref('PaymentRequest', related_name='approvals')
    action = models.CharField(max_length=32)
    reason = models.TextField(blank=True, default='')
    user_id = models.CharField(max_length=64)
    evidence = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'payment_approvals'


class EmployeeAdvance(LedgerRecord):
    number = models.CharField(max_length=100)
    purchase_order = ref('PurchaseOrder', null=True, related_name='employee_advances')
    expense = ref('PurchaseExpense', null=True, related_name='employee_advances')
    employee_user_id = models.CharField(max_length=64)
    supplier_name = models.CharField(max_length=255)
    amount = amount()
    paid_date = models.DateField()
    voucher = models.CharField(max_length=160, blank=True, default='')
    bank_account = models.CharField(max_length=255, blank=True, default='')
    bank_name = models.CharField(max_length=255, blank=True, default='')
    note = models.TextField(blank=True, default='')
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'employee_advances'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['ledger', 'voucher'], condition=~Q(voucher=''), name='advance_voucher_unique'),
            models.CheckConstraint(condition=Q(amount__gt=0), name='advance_amount_positive'),
            models.CheckConstraint(condition=(Q(purchase_order__isnull=False, expense__isnull=True) | Q(purchase_order__isnull=True, expense__isnull=False)), name='advance_one_source'),
        ]


class ExpenseBeneficiary(LedgerRecord):
    expense = ref('PurchaseExpense', related_name='beneficiaries')
    task_product = ref('TaskProduct', related_name='expense_benefits')
    quantity = quantity_field(null=True)
    weight = quantity_field(null=True)
    volume = quantity_field(null=True)
    price = amount(null=True)
    business_amount = amount(null=True)
    unit = models.CharField(max_length=32, blank=True, default='')
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'expense_beneficiaries'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['expense', 'task_product'], name='expense_product_unique')]


class ExpenseBusinessLink(LedgerRecord):
    """Explicit, frozen business document -> source product association."""
    expense = ref('PurchaseExpense', related_name='business_links')
    purchase_order = ref('PurchaseOrder', related_name='expense_business_links')
    task_product = ref('TaskProduct', related_name='expense_business_links')
    goods_amount = amount()
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'expense_business_links'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['expense', 'purchase_order', 'task_product'], name='expense_business_product_unique'),
            models.CheckConstraint(condition=Q(goods_amount__gte=0), name='expense_business_value_nonnegative'),
        ]


class ExpenseCostVersion(LedgerRecord):
    expense = ref('PurchaseExpense', related_name='cost_versions')
    version = models.PositiveIntegerField()
    method = models.CharField(max_length=16, choices=[(x, x) for x in ('amount', 'quantity', 'weight', 'volume', 'price', 'manual', 'equal')])
    reason = models.TextField()
    basis_snapshot = models.JSONField(default=list)
    previous_snapshot = models.JSONField(default=list)

    class Meta(LedgerRecord.Meta):
        db_table = 'expense_cost_versions'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['expense', 'version'], name='expense_cost_version_unique')]


class ExpenseCostLine(LedgerRecord):
    cost_version = ref('ExpenseCostVersion', related_name='lines')
    task_product = ref('TaskProduct', related_name='expense_cost_lines')
    amount = amount()
    ratio = models.DecimalField(max_digits=20, decimal_places=10)
    basis = models.DecimalField(max_digits=24, decimal_places=6)
    source_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = 'expense_cost_lines'
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=['cost_version', 'task_product'], name='expense_cost_product_unique'),
            models.CheckConstraint(condition=Q(amount__gte=0, ratio__gte=0, basis__gte=0), name='expense_cost_nonnegative'),
        ]


class InvoiceProductLine(LedgerRecord):
    invoice = ref('InputInvoice', related_name='product_lines')
    line_no = models.PositiveIntegerField()
    name = models.CharField(max_length=500)
    specification = models.CharField(max_length=500, blank=True, default='')
    unit = models.CharField(max_length=32, blank=True, default='')
    quantity = quantity_field(null=True)
    unit_price = models.DecimalField(max_digits=22, decimal_places=6, null=True)
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4)
    net_amount = amount()
    tax_amount = amount()
    total_amount = amount()

    class Meta(LedgerRecord.Meta):
        db_table = 'invoice_product_lines'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['invoice', 'line_no'], name='invoice_product_line_unique')]


class SettlementReminder(LedgerRecord):
    object_type = models.CharField(max_length=32)
    object_id = models.UUIDField()
    recipient_user_id = models.CharField(max_length=64)
    content = models.TextField()

    class Meta(LedgerRecord.Meta):
        db_table = 'settlement_reminders'
        indexes = [models.Index(fields=['object_type', 'object_id', 'created_at'], name='settlement_reminder_idx')]


class SettlementJob(LedgerRecord):
    kind = models.CharField(max_length=16, choices=[('recognition', '发票识别'), ('export', '结算导出'), ('handoff', '财务交接包')])
    invoice = ref('InputInvoice', null=True, related_name='recognition_jobs')
    requester_user_id = models.CharField(max_length=64)
    status = models.CharField(max_length=16, default='queued', choices=[(x, x) for x in ('queued', 'running', 'done', 'failed')])
    payload = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    error = models.TextField(blank=True, default='')
    attempts = models.PositiveIntegerField(default=0)
    lease_token = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    source_version = models.PositiveBigIntegerField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = 'settlement_jobs'
        indexes = [models.Index(fields=['status', 'lease_until', 'created_at'], name='settlement_job_queue_idx')]
