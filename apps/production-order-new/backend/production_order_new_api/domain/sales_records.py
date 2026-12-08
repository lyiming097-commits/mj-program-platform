import uuid

from django.core.validators import MinValueValidator
from django.db import models


class SalesRecordAuditFields(models.Model):
    created_by_id = models.CharField(max_length=64, blank=True, default="")
    created_by_name = models.CharField(max_length=128, blank=True, default="")
    updated_by_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


def new_business_order_number():
    return "DD-" + uuid.uuid4().hex[:20].upper()


class SalesOrderRecord(SalesRecordAuditFields):
    """Local source of truth for the CRM-style sales order workspace."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    business_no = models.CharField(max_length=32, unique=True, default=new_business_order_number, editable=False)
    lifecycle = models.CharField(max_length=16, default="preorder", choices=[("preorder", "预订单"), ("confirmed", "正式订单"), ("completed", "已结单"), ("cancelled", "已取消")])
    production_status = models.CharField(max_length=16, default="pending", choices=[("pending", "未开始"), ("preparing", "准备中"), ("producing", "生产中"), ("completed", "已完成"), ("not_required", "无需生产")])
    contract_register_mode = models.BooleanField(default=False)
    execution_history = models.JSONField(default=list, blank=True)
    order_no = models.CharField(max_length=128, blank=True, default="")
    project_name = models.CharField(max_length=255, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=255, blank=True, default="")
    business_user_id = models.CharField(max_length=64, blank=True, default="")
    business_user_name = models.CharField(max_length=255, blank=True, default="")
    contract_type = models.CharField(max_length=32, blank=True, default="")
    signing_date = models.DateField(null=True, blank=True)
    buyer_name = models.CharField(max_length=255, blank=True, default="")
    seller_name = models.CharField(max_length=255, blank=True, default="")
    contract_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    details = models.JSONField(default=dict, blank=True)
    split_product_lines = models.JSONField(default=list, blank=True)
    auxiliary_expenses = models.JSONField(default=list, blank=True)
    crm_opportunity_id = models.CharField(max_length=128, blank=True, default="")
    crm_opportunity_snapshot = models.JSONField(default=dict, blank=True)
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    crm_company_entity_id = models.CharField(max_length=128, blank=True, default="")
    crm_company_entity_snapshot = models.JSONField(default=dict, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by_id = models.CharField(max_length=64, blank=True, default="")
    locked_by_name = models.CharField(max_length=128, blank=True, default="")
    split_locked_at = models.DateTimeField(null=True, blank=True)
    split_locked_by_id = models.CharField(max_length=64, blank=True, default="")
    split_locked_by_name = models.CharField(max_length=128, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by_id = models.CharField(max_length=64, blank=True, default="")
    archived_by_name = models.CharField(max_length=128, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_sales_orders"
        ordering = ["-updated_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["crm_opportunity_id"], condition=~models.Q(crm_opportunity_id="") & models.Q(deleted_at__isnull=True), name="uniq_active_sales_opportunity"),
            models.UniqueConstraint(
                fields=["order_no"],
                condition=~models.Q(order_no=""),
                name="uniq_sales_order_no",
            ),
            models.CheckConstraint(
                condition=models.Q(contract_amount__gte=0),
                name="chk_sales_order_amount",
            ),
        ]
        indexes = [
            models.Index(fields=["crm_customer_id", "deleted_at"], name="idx_sales_order_customer"),
            models.Index(fields=["owner_user_id", "deleted_at"], name="idx_sales_order_owner"),
        ]


class SalesOrderLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(SalesOrderRecord, related_name="lines", on_delete=models.CASCADE)
    sort_order = models.PositiveIntegerField(default=0)
    crm_product_line_id = models.CharField(max_length=128, blank=True, default="")
    crm_product_id = models.CharField(max_length=128, blank=True, default="")
    kingdee_code = models.CharField(max_length=128, blank=True, default="")
    product_name = models.CharField(max_length=255, blank=True, default="")
    specification = models.CharField(max_length=255, blank=True, default="")
    brand_model = models.CharField(max_length=255, blank=True, default="")
    customization_type = models.CharField(
        max_length=16, default="standard", choices=[("custom", "定制"), ("standard", "标准")],
    )
    unit = models.CharField(max_length=32, blank=True, default="")
    quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )
    unit_price = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    other_note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "production_sales_order_lines"
        ordering = ["order_id", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "crm_product_line_id"],
                condition=~models.Q(crm_product_line_id=""),
                name="uniq_sales_order_line_ref",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        quantity__gte=0,
                        unit_price__gte=0,
                        tax_rate__gte=0,
                        tax_rate__lte=100,
                        amount__gte=0,
                    )
                ),
                name="chk_sales_line_values",
            ),
            models.CheckConstraint(
                condition=models.Q(customization_type__in=["custom", "standard"]),
                name="chk_sales_line_customization",
            ),
        ]
        indexes = [
            models.Index(fields=["order", "sort_order"], name="idx_sales_line_order"),
            models.Index(fields=["crm_product_id"], name="idx_sales_line_product"),
        ]


class SalesShipmentRecord(SalesRecordAuditFields):
    STATUS_ACTIVE = "有效"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = [(STATUS_ACTIVE, "有效"), (STATUS_VOID, "已作废")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        SalesOrderRecord,
        null=True,
        blank=True,
        related_name="shipments",
        on_delete=models.PROTECT,
    )
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=128, blank=True, default="")
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    crm_company_entity_id = models.CharField(max_length=128, blank=True, default="")
    crm_company_entity_snapshot = models.JSONField(default=dict, blank=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    shipment_date = models.DateField()
    logistics_company = models.CharField(max_length=128, blank=True, default="")
    tracking_no = models.CharField(max_length=128, blank=True, default="")
    actual_freight = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    registrar = models.CharField(max_length=128, blank=True, default="")
    delivery_address = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by_id = models.CharField(max_length=64, blank=True, default="")
    voided_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_sales_shipments"
        ordering = ["-shipment_date", "-created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(actual_freight__gte=0),
                name="chk_sales_ship_freight",
            ),
        ]
        indexes = [
            models.Index(fields=["order", "status"], name="idx_sales_ship_order"),
            models.Index(fields=["crm_customer_id", "status"], name="idx_sales_ship_customer"),
            models.Index(fields=["crm_company_entity_id"], name="idx_sales_ship_company"),
            models.Index(fields=["shipment_date", "status"], name="idx_sales_ship_date"),
            models.Index(fields=["tracking_no"], name="idx_sales_ship_tracking"),
        ]


class SalesShipmentLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shipment = models.ForeignKey(SalesShipmentRecord, related_name="lines", on_delete=models.CASCADE)
    crm_product_line_id = models.CharField(max_length=128, blank=True, default="")
    crm_product_id = models.CharField(max_length=128, blank=True, default="")
    source_contract_line_id = models.CharField(max_length=128, blank=True, default="")
    kingdee_code = models.CharField(max_length=128, blank=True, default="")
    product_name = models.CharField(max_length=255, blank=True, default="")
    specification = models.CharField(max_length=255, blank=True, default="")
    brand_model = models.CharField(max_length=255, blank=True, default="")
    unit = models.CharField(max_length=32, blank=True, default="")
    order_quantity_snapshot = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    shipped_quantity = models.DecimalField(
        max_digits=14,
        decimal_places=3,
        validators=[MinValueValidator(0.001)],
    )
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "production_sales_shipment_lines"
        ordering = ["shipment_id", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["shipment", "crm_product_line_id"],
                condition=~models.Q(crm_product_line_id=""),
                name="uniq_sales_ship_line_ref",
            ),
            models.CheckConstraint(
                condition=models.Q(order_quantity_snapshot__gte=0, shipped_quantity__gt=0),
                name="chk_sales_ship_line_qty",
            ),
        ]
        indexes = [models.Index(fields=["shipment", "sort_order"], name="idx_sales_ship_line")]


class SalesInvoiceRecord(SalesRecordAuditFields):
    STATUS_APPLICATION = "申请开票"
    STATUS_ISSUED = "已开票"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = [
        (STATUS_APPLICATION, "申请开票"),
        (STATUS_ISSUED, "已开票"),
        (STATUS_VOID, "已作废"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    crm_company_entity_id = models.CharField(max_length=128, blank=True, default="")
    crm_company_entity_snapshot = models.JSONField(default=dict, blank=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    non_order_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    invoice_type = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_APPLICATION)
    invoice_number = models.CharField(max_length=128, blank=True, default="")
    invoice_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "production_sales_invoices"
        ordering = ["-updated_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice_number"],
                condition=~models.Q(invoice_number="") & ~models.Q(status="已作废"),
                name="uniq_sales_invoice_no",
            ),
            models.CheckConstraint(
                condition=models.Q(non_order_amount__gte=0, total_amount__gte=0),
                name="chk_sales_inv_amounts",
            ),
        ]
        indexes = [
            models.Index(fields=["crm_customer_id", "status"], name="idx_sales_inv_customer"),
            models.Index(fields=["status", "updated_at"], name="idx_sales_inv_status"),
        ]


class SalesInvoiceAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(SalesInvoiceRecord, related_name="allocations", on_delete=models.CASCADE)
    order = models.ForeignKey(
        SalesOrderRecord,
        related_name="invoice_allocations",
        on_delete=models.PROTECT,
    )
    order_no_snapshot = models.CharField(max_length=128, blank=True, default="")
    project_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "production_sales_invoice_allocations"
        ordering = ["invoice_id", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "order"],
                name="uniq_sales_inv_alloc_order",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="chk_sales_inv_alloc_amt",
            ),
        ]


class SalesPaymentRecord(SalesRecordAuditFields):
    STATUS_RECEIVED = "已收款"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = [(STATUS_RECEIVED, "已收款"), (STATUS_VOID, "已作废")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    crm_company_entity_id = models.CharField(max_length=128, blank=True, default="")
    crm_company_entity_snapshot = models.JSONField(default=dict, blank=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    non_order_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_RECEIVED)
    payment_number = models.CharField(max_length=128, blank=True, default="")
    payment_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "production_sales_payments"
        ordering = ["-updated_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["payment_number"],
                condition=~models.Q(payment_number="") & ~models.Q(status="已作废"),
                name="uniq_sales_payment_no",
            ),
            models.CheckConstraint(
                condition=models.Q(non_order_amount__gte=0, total_amount__gte=0),
                name="chk_sales_pay_amounts",
            ),
        ]
        indexes = [
            models.Index(fields=["crm_customer_id", "status"], name="idx_sales_pay_customer"),
            models.Index(fields=["status", "updated_at"], name="idx_sales_pay_status"),
        ]


class SalesPaymentAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(SalesPaymentRecord, related_name="allocations", on_delete=models.CASCADE)
    order = models.ForeignKey(
        SalesOrderRecord,
        related_name="payment_record_allocations",
        on_delete=models.PROTECT,
    )
    order_no_snapshot = models.CharField(max_length=128, blank=True, default="")
    project_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "production_sales_payment_allocations"
        ordering = ["payment_id", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "order"],
                name="uniq_sales_pay_alloc_order",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="chk_sales_pay_alloc_amt",
            ),
        ]


class SalesExpenseRecord(SalesRecordAuditFields):
    STATUS_PENDING = "待分摊"
    STATUS_ALLOCATING = "分摊中"
    STATUS_ARCHIVED = "已归集"
    STATUS_CHOICES = [
        (STATUS_PENDING, "待分摊"),
        (STATUS_ALLOCATING, "分摊中"),
        (STATUS_ARCHIVED, "已归集"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=128, blank=True, default="")
    name = models.CharField(max_length=255)
    expense_type = models.CharField(max_length=64, blank=True, default="其他")
    expense_date = models.DateField()
    crm_company_entity_id = models.CharField(max_length=128, blank=True, default="")
    crm_company_entity_snapshot = models.JSONField(default=dict, blank=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_sales_expenses"
        ordering = ["-expense_date", "-updated_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(total_amount__gt=0),
                name="chk_sales_exp_total",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "deleted_at"], name="idx_sales_exp_status"),
            models.Index(fields=["expense_date", "deleted_at"], name="idx_sales_exp_date"),
            models.Index(fields=["owner_user_id", "deleted_at"], name="idx_sales_exp_owner"),
            models.Index(fields=["created_by_id", "deleted_at"], name="idx_sales_exp_creator"),
        ]


class SalesExpenseAllocation(models.Model):
    TARGET_SALESPERSON = "salesperson"
    TARGET_CUSTOMER = "customer"
    TARGET_ORDER = "order"
    TARGET_CHOICES = [
        (TARGET_SALESPERSON, "业务员"),
        (TARGET_CUSTOMER, "客户"),
        (TARGET_ORDER, "订单"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(SalesExpenseRecord, related_name="allocations", on_delete=models.CASCADE)
    target_level = models.CharField(max_length=16, choices=TARGET_CHOICES)
    salesperson_user_id = models.CharField(max_length=64, blank=True, default="")
    salesperson_name = models.CharField(max_length=255, blank=True, default="")
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    order = models.ForeignKey(
        SalesOrderRecord,
        null=True,
        blank=True,
        related_name="sales_expense_allocations",
        on_delete=models.PROTECT,
    )
    order_no_snapshot = models.CharField(max_length=128, blank=True, default="")
    project_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=16, decimal_places=2, validators=[MinValueValidator(0.01)])
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "production_sales_expense_allocations"
        ordering = ["expense_id", "sort_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        target_level="salesperson",
                        salesperson_user_id__gt="",
                        crm_customer_id="",
                        order__isnull=True,
                    )
                    | models.Q(
                        target_level="customer",
                        crm_customer_id__gt="",
                        order__isnull=True,
                    )
                    | models.Q(target_level="order", order__isnull=False)
                ),
                name="chk_sales_exp_alloc_shape",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="chk_sales_exp_alloc_amt",
            ),
            models.UniqueConstraint(
                fields=["expense", "salesperson_user_id"],
                condition=models.Q(target_level="salesperson"),
                name="uniq_sales_exp_alloc_sales",
            ),
            models.UniqueConstraint(
                fields=["expense", "crm_customer_id"],
                condition=models.Q(target_level="customer"),
                name="uniq_sales_exp_alloc_cust",
            ),
            models.UniqueConstraint(
                fields=["expense", "order"],
                condition=models.Q(target_level="order", order__isnull=False),
                name="uniq_sales_exp_alloc_order",
            ),
        ]


class SalesRecordAttachment(models.Model):
    OWNER_ORDER = "order"
    OWNER_SHIPMENT = "shipment"
    OWNER_INVOICE = "invoice"
    OWNER_PAYMENT = "payment"
    OWNER_EXPENSE = "expense"
    OWNER_CHOICES = [
        (OWNER_ORDER, "订单"),
        (OWNER_SHIPMENT, "发货"),
        (OWNER_INVOICE, "开票"),
        (OWNER_PAYMENT, "收款"),
        (OWNER_EXPENSE, "费用"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_type = models.CharField(max_length=16, choices=OWNER_CHOICES)
    order = models.ForeignKey(
        SalesOrderRecord,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    shipment = models.ForeignKey(
        SalesShipmentRecord,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    invoice = models.ForeignKey(
        SalesInvoiceRecord,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    payment = models.ForeignKey(
        SalesPaymentRecord,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    expense = models.ForeignKey(
        SalesExpenseRecord,
        null=True,
        blank=True,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    name = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=500, blank=True, default="")
    content_type = models.CharField(max_length=128, blank=True, default="")
    size = models.PositiveBigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    uploaded_by_id = models.CharField(max_length=64, blank=True, default="")
    uploaded_by_name = models.CharField(max_length=128, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_sales_attachments"
        ordering = ["uploaded_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        owner_type="order",
                        order__isnull=False,
                        shipment__isnull=True,
                        invoice__isnull=True,
                        payment__isnull=True,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="shipment",
                        order__isnull=True,
                        shipment__isnull=False,
                        invoice__isnull=True,
                        payment__isnull=True,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="invoice",
                        order__isnull=True,
                        shipment__isnull=True,
                        invoice__isnull=False,
                        payment__isnull=True,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="payment",
                        order__isnull=True,
                        shipment__isnull=True,
                        invoice__isnull=True,
                        payment__isnull=False,
                        expense__isnull=True,
                    )
                    | models.Q(
                        owner_type="expense",
                        order__isnull=True,
                        shipment__isnull=True,
                        invoice__isnull=True,
                        payment__isnull=True,
                        expense__isnull=False,
                    )
                ),
                name="chk_sales_attach_owner",
            ),
            models.UniqueConstraint(
                fields=["storage_key"],
                condition=~models.Q(storage_key=""),
                name="uniq_sales_attach_storage",
            ),
        ]
        indexes = [
            models.Index(fields=["owner_type", "deleted_at"], name="idx_sales_attach_owner"),
        ]
