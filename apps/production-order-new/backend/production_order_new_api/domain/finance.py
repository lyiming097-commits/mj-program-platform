import uuid

from django.core.validators import MinValueValidator
from django.db import models

from .orders import OrderProduct, ProductionOrder


class FinanceTask(models.Model):
    KIND_CHOICES = [("invoice", "开票"), ("payment", "收款")]
    PHASE_CHOICES = [("application", "申请"), ("execution", "财务执行"), ("handoff", "业务交接")]
    STATUS_CHOICES = [
        ("draft", "草稿"),
        ("pending", "待处理"),
        ("processing", "处理中"),
        ("completed", "已完成"),
        ("rejected", "已退回"),
        ("cancelled", "已取消"),
    ]

    task_no = models.CharField(max_length=64, primary_key=True)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    phase = models.CharField(max_length=16, choices=PHASE_CHOICES, default="application")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    customer = models.CharField(max_length=255)
    # CRM is the authoritative customer master.  Keep the display name for
    # historical documents and persist the CRM identity observed at creation.
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    company_entity_id = models.CharField(max_length=128, blank=True, default="")
    company_entity_snapshot = models.JSONField(default=dict, blank=True)
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    invoice_type = models.CharField(max_length=64, blank=True, default="")
    invoice_attribute = models.CharField(max_length=80, blank=True, default="")
    payment_attribute = models.CharField(max_length=80, blank=True, default="")
    payment_method = models.CharField(max_length=80, blank=True, default="")
    requested_at = models.DateTimeField(null=True, blank=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    handed_off_at = models.DateTimeField(null=True, blank=True)
    requested_by_id = models.CharField(max_length=64, blank=True, default="")
    requested_by = models.CharField(max_length=128, blank=True, default="")
    handled_by = models.CharField(max_length=128, blank=True, default="")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_finance_tasks"
        ordering = ["-created_at", "task_no"]
        indexes = [
            models.Index(fields=["kind", "phase", "status"], name="idx_fin_task_flow"),
            models.Index(fields=["crm_customer_id"], name="idx_fin_task_crm_customer"),
        ]


class FinanceTaskItem(models.Model):
    task = models.ForeignKey(FinanceTask, related_name="items", on_delete=models.CASCADE)
    order = models.ForeignKey(ProductionOrder, null=True, blank=True, related_name="finance_task_items", on_delete=models.SET_NULL)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="finance_task_items", on_delete=models.SET_NULL)
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    completed_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "production_finance_task_items"
        ordering = ["task_id", "id"]


class PaymentReceipt(models.Model):
    STATUS_CHOICES = [("unclaimed", "待认领"), ("partial", "部分核销"), ("claimed", "已核销")]

    receipt_no = models.CharField(max_length=64, primary_key=True)
    customer = models.CharField(max_length=255)
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    company_entity_id = models.CharField(max_length=128, blank=True, default="")
    company_entity_snapshot = models.JSONField(default=dict, blank=True)
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    allocated_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    received_at = models.DateTimeField()
    payment_method = models.CharField(max_length=80, default="银行转账")
    bank_reference = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="unclaimed")
    created_by_id = models.CharField(max_length=64, blank=True, default="")
    created_by = models.CharField(max_length=128, blank=True, default="")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_payment_receipts"
        ordering = ["-received_at", "receipt_no"]
        indexes = [
            models.Index(fields=["customer", "status"], name="idx_receipt_customer"),
            models.Index(fields=["crm_customer_id"], name="idx_receipt_crm_customer"),
        ]


class PaymentAllocation(models.Model):
    receipt = models.ForeignKey(PaymentReceipt, related_name="allocations", on_delete=models.CASCADE)
    order = models.ForeignKey(ProductionOrder, related_name="payment_allocations", on_delete=models.PROTECT)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="payment_allocations", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    refunded_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    refunded_by = models.CharField(max_length=128, blank=True, default="")
    refunded_at = models.DateTimeField(null=True, blank=True)
    refund_note = models.TextField(blank=True, default="")
    allocated_by = models.CharField(max_length=128, blank=True, default="")
    allocated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_payment_allocations"
        ordering = ["receipt_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["receipt", "order"],
                condition=models.Q(product__isnull=True),
                name="uniq_receipt_order_level",
            ),
            models.UniqueConstraint(
                fields=["receipt", "order", "product"],
                condition=models.Q(product__isnull=False),
                name="uniq_receipt_order_product",
            ),
        ]


class Expense(models.Model):
    STATUS_CHOICES = [("pending", "待分摊"), ("partial", "部分分摊"), ("allocated", "已分摊")]

    expense_no = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255, blank=True, default="")
    category = models.CharField(max_length=80)
    subject = models.CharField(max_length=80, blank=True, default="")
    customer = models.CharField(max_length=255, blank=True, default="")
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    company_entity_id = models.CharField(max_length=128, blank=True, default="")
    company_entity_snapshot = models.JSONField(default=dict, blank=True)
    sales = models.CharField(max_length=80, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    allocated_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    incurred_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    created_by_id = models.CharField(max_length=64, blank=True, default="")
    created_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_expenses"
        ordering = ["-incurred_at", "expense_no"]
        indexes = [
            models.Index(fields=["sales", "status"], name="idx_expense_sales_status"),
            models.Index(fields=["crm_customer_id"], name="idx_expense_crm_customer"),
            models.Index(fields=["company_entity_id"], name="idx_expense_company"),
        ]


class ExpenseAllocation(models.Model):
    TARGET_SALESPERSON = "salesperson"
    TARGET_CUSTOMER = "customer"
    TARGET_ORDER = "order"
    TARGET_CHOICES = [
        (TARGET_SALESPERSON, "业务员"),
        (TARGET_CUSTOMER, "客户"),
        (TARGET_ORDER, "订单"),
    ]

    expense = models.ForeignKey(Expense, related_name="allocations", on_delete=models.CASCADE)
    target_level = models.CharField(max_length=24, choices=TARGET_CHOICES, default=TARGET_ORDER)
    target_id = models.CharField(max_length=128, blank=True, default="")
    target_snapshot = models.JSONField(default=dict, blank=True)
    order = models.ForeignKey(
        ProductionOrder,
        null=True,
        blank=True,
        related_name="expense_allocations",
        on_delete=models.PROTECT,
    )
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="expense_allocations", on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    allocated_by = models.CharField(max_length=128, blank=True, default="")
    allocated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_expense_allocations"
        ordering = ["expense_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["expense", "order"],
                condition=models.Q(target_level="order", order__isnull=False, product__isnull=True),
                name="uniq_expense_order_level",
            ),
            models.UniqueConstraint(
                fields=["expense", "order", "product"],
                condition=models.Q(target_level="order", order__isnull=False, product__isnull=False),
                name="uniq_expense_order_product",
            ),
            models.UniqueConstraint(
                fields=["expense", "target_level", "target_id"],
                condition=models.Q(target_level__in=["salesperson", "customer"]),
                name="uniq_expense_named_target",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(target_level="order", order__isnull=False)
                    | models.Q(
                        target_level__in=["salesperson", "customer"],
                        order__isnull=True,
                        product__isnull=True,
                    ) & ~models.Q(target_id="")
                ),
                name="chk_expense_target_shape",
            ),
        ]


class FinanceAttachment(models.Model):
    OWNER_FINANCE_TASK = "finance_task"
    OWNER_PAYMENT_RECEIPT = "payment_receipt"
    OWNER_EXPENSE = "expense"
    OWNER_CHOICES = [
        (OWNER_FINANCE_TASK, "财务任务"),
        (OWNER_PAYMENT_RECEIPT, "到账记录"),
        (OWNER_EXPENSE, "费用记录"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_type = models.CharField(max_length=32, choices=OWNER_CHOICES)
    finance_task = models.ForeignKey(
        FinanceTask,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    payment_receipt = models.ForeignKey(
        PaymentReceipt,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    expense = models.ForeignKey(
        Expense,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    name = models.CharField(max_length=255)
    stored_name = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=128, blank=True, default="")
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by_id = models.CharField(max_length=64, blank=True, default="")
    uploaded_by = models.CharField(max_length=128, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_finance_attachments"
        ordering = ["uploaded_at", "id"]
        indexes = [
            models.Index(fields=["owner_type", "deleted_at"], name="idx_fin_attach_owner"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        owner_type="finance_task",
                        finance_task__isnull=False,
                        payment_receipt__isnull=True,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="payment_receipt",
                        finance_task__isnull=True,
                        payment_receipt__isnull=False,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="expense",
                        finance_task__isnull=True,
                        payment_receipt__isnull=True,
                        expense__isnull=False,
                    )
                ),
                name="chk_fin_attach_owner_exact",
            ),
        ]


class BonusSettlement(models.Model):
    STATUS_CHOICES = [("draft", "试算"), ("settled", "已结算"), ("paid", "已发放")]

    settlement_no = models.CharField(max_length=64, primary_key=True)
    sales = models.CharField(max_length=80)
    period_start = models.DateField()
    period_end = models.DateField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    sales_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    cost_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    own_factory_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    expense_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    sales_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    own_product_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    net_profit_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    rate_snapshot = models.JSONField(default=dict, blank=True)
    reviewer = models.CharField(max_length=128, blank=True, default="")
    settled_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.CharField(max_length=128, blank=True, default="")
    payment_reference = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_bonus_settlements"
        ordering = ["-period_end", "sales"]


class BonusSettlementItem(models.Model):
    settlement = models.ForeignKey(BonusSettlement, related_name="items", on_delete=models.CASCADE)
    order = models.ForeignKey(ProductionOrder, null=True, blank=True, related_name="bonus_items", on_delete=models.SET_NULL)
    order_label = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    cost_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    expense_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    own_factory_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    net_profit_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    sales_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    own_product_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    net_profit_bonus = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    class Meta:
        db_table = "production_bonus_settlement_items"
        ordering = ["settlement_id", "id"]
