from django.core.validators import MinValueValidator
from django.db import models


class ProductionOrder(models.Model):
    TYPE_EXTERNAL = "external"
    TYPE_INTERNAL = "internal"
    TYPE_PREORDER = "preorder"
    TYPE_CHOICES = [
        (TYPE_EXTERNAL, "外部销售订单"),
        (TYPE_INTERNAL, "内部需求订单"),
        (TYPE_PREORDER, "预订单"),
    ]
    PREORDER_STATUS_CHOICES = [
        ("none", "未申请"),
        ("pending", "审批中"),
        ("approved", "已通过"),
        ("rejected", "已驳回"),
        ("void", "已作废"),
    ]

    STAGE_CONTRACT = "contract"
    STAGE_POOL = "pool"
    STAGE_RUNNING = "running"
    STAGE_CLOSING = "closing"
    STAGE_DONE = "done"
    STAGE_VOID = "void"
    STAGE_CHOICES = [
        (STAGE_CONTRACT, "合同中"),
        (STAGE_POOL, "未接单"),
        (STAGE_RUNNING, "执行中"),
        (STAGE_CLOSING, "收尾中"),
        (STAGE_DONE, "已完成"),
        (STAGE_VOID, "已作废"),
    ]

    STEP_CONTRACT = "contract"
    STEP_PENDING = "pending"
    STEP_PURCHASE = "purchase"
    STEP_ASSEMBLY = "assembly"
    STEP_QUALITY = "quality"
    STEP_WAREHOUSE = "warehouse"
    STEP_SHIPPING = "shipping"
    STEP_INVOICE = "invoice"
    STEP_PAYMENT = "payment"
    STEP_EXPENSE = "expense"
    STEP_ARCHIVE = "archive"
    STEP_CHOICES = [
        (STEP_CONTRACT, "合同"),
        (STEP_PENDING, "接单"),
        (STEP_PURCHASE, "备料"),
        (STEP_ASSEMBLY, "装配"),
        (STEP_QUALITY, "检验"),
        (STEP_WAREHOUSE, "入库"),
        (STEP_SHIPPING, "出库"),
        (STEP_INVOICE, "开票"),
        (STEP_PAYMENT, "收款"),
        (STEP_EXPENSE, "费用"),
        (STEP_ARCHIVE, "归档"),
    ]

    order_no = models.CharField(max_length=40, primary_key=True)
    title = models.CharField(max_length=255)
    customer = models.CharField(max_length=255)
    # CRM is the source of truth for external customers.  Keep the display
    # name denormalized for historical readability, while retaining the
    # stable CRM identity and the values used when the order was created.
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    order_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default=TYPE_EXTERNAL)
    internal_attribute = models.CharField(max_length=80, blank=True, default="")
    acceptance_basis = models.CharField(max_length=24, blank=True, default="")
    preorder_status = models.CharField(max_length=16, choices=PREORDER_STATUS_CHOICES, default="none")
    preorder_data = models.JSONField(default=dict, blank=True)
    preorder_approved_at = models.DateTimeField(null=True, blank=True)
    stage = models.CharField(max_length=16, choices=STAGE_CHOICES, default=STAGE_CONTRACT)
    current_step = models.CharField(max_length=16, choices=STEP_CHOICES, default=STEP_CONTRACT)
    sales_id = models.CharField(max_length=64, blank=True, default="")
    sales = models.CharField(max_length=80, blank=True, default="")
    owner_id = models.CharField(max_length=64, blank=True, default="")
    owner = models.CharField(max_length=80, blank=True, default="")
    urgency = models.CharField(max_length=16, blank=True, default="正常")
    payment_terms = models.CharField(max_length=255, blank=True, default="")
    ship_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    cost_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    logistics_status = models.CharField(max_length=255, blank=True, default="未出库")
    invoice_status = models.CharField(max_length=80, blank=True, default="未开票")
    payment_status = models.CharField(max_length=80, blank=True, default="未收款")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    shipping_requirements = models.JSONField(default=dict, blank=True)
    archive_evidence = models.JSONField(default=dict, blank=True)
    expenses_confirmed_at = models.DateTimeField(null=True, blank=True)
    extra = models.JSONField(default=dict, blank=True)
    version = models.PositiveBigIntegerField(default=1)
    accepted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=128, blank=True, default="")
    updated_by = models.CharField(max_length=128, blank=True, default="")
    deleted_by = models.CharField(max_length=128, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_orders"
        ordering = ["-created_at", "order_no"]
        indexes = [
            models.Index(fields=["stage", "current_step"], name="idx_po_stage_step"),
            models.Index(fields=["sales", "stage"], name="idx_po_sales_stage"),
            models.Index(fields=["owner", "stage"], name="idx_po_owner_stage"),
            models.Index(fields=["customer"], name="idx_po_customer"),
            models.Index(fields=["crm_customer_id"], name="idx_po_crm_customer"),
            models.Index(fields=["ship_date"], name="idx_po_ship_date"),
            models.Index(fields=["deleted_at", "updated_at"], name="idx_po_deleted_updated"),
        ]

    def __str__(self):
        return f"{self.order_no} {self.title}"


class OrderProduct(models.Model):
    TYPE_STANDARD = "standard"
    TYPE_CUSTOM = "custom"
    TYPE_CHOICES = [(TYPE_STANDARD, "标准产品"), (TYPE_CUSTOM, "定制产品")]
    STEP_CHOICES = [
        ("pending", "接单"),
        ("purchase", "备料"),
        ("assembly", "装配"),
        ("quality", "检验"),
        ("warehouse", "入库"),
        ("shipped", "出库"),
        ("delivered", "已签收交付"),
    ]

    product_no = models.CharField(max_length=48, primary_key=True)
    order = models.ForeignKey(ProductionOrder, related_name="products", on_delete=models.CASCADE)
    sequence = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=255)
    specification = models.CharField(max_length=255, blank=True, default="")
    product_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default=TYPE_STANDARD)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, validators=[MinValueValidator(0.001)])
    unit = models.CharField(max_length=24, default="件")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    due_date = models.DateField(null=True, blank=True)
    current_step = models.CharField(max_length=16, choices=STEP_CHOICES, default="pending")
    step_index = models.PositiveSmallIntegerField(default=0)
    completed_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    shipped_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    delivered_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    logistics_status = models.CharField(max_length=255, blank=True, default="未出库")
    requirement = models.TextField(blank=True, default="")
    custom_requirements = models.JSONField(default=dict, blank=True)
    process_hours = models.JSONField(default=dict, blank=True)
    attachments = models.JSONField(default=list, blank=True)
    # ``none`` was the legacy JSON-prototype value for "不拆单".  Persist the
    # explicit domain value for newly-created products so the first material
    # operation can proceed without an extra, otherwise redundant, split
    # decision dialog.  Existing rows are normalized by migration 0029.
    split_mode = models.CharField(max_length=16, default="no_split")
    invoice_completed_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    payment_completed_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    remark = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_order_products"
        ordering = ["order_id", "sequence", "product_no"]
        indexes = [
            models.Index(fields=["order", "current_step"], name="idx_pop_order_step"),
            models.Index(fields=["due_date"], name="idx_pop_due_date"),
        ]

    @property
    def amount(self):
        return self.quantity * self.unit_price


class ProductSplitItem(models.Model):
    CATEGORY_CHOICES = [
        ("finished", "成品"),
        ("module", "部件"),
        ("part", "零件"),
        ("external", "临时外采"),
    ]

    split_no = models.CharField(max_length=64, unique=True)
    product = models.ForeignKey(OrderProduct, related_name="split_items", on_delete=models.CASCADE)
    sequence = models.PositiveIntegerField(default=0)
    category = models.CharField(max_length=16, choices=CATEGORY_CHOICES)
    sub_category = models.CharField(max_length=32, blank=True, default="")
    code = models.CharField(max_length=64, blank=True, default="")
    name = models.CharField(max_length=255)
    brand = models.CharField(max_length=80, blank=True, default="")
    source = models.CharField(max_length=80, blank=True, default="")
    owner = models.CharField(max_length=80, blank=True, default="")
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    unit = models.CharField(max_length=24, default="件")
    current_step = models.CharField(max_length=16, choices=OrderProduct.STEP_CHOICES, default="pending")
    step_index = models.PositiveSmallIntegerField(default=0)
    process_hours = models.JSONField(default=dict, blank=True)
    drawings = models.JSONField(default=list, blank=True)
    extra = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_product_split_items"
        ordering = ["product_id", "sequence", "id"]
        indexes = [models.Index(fields=["product", "category"], name="idx_split_product_cat")]


class WorkflowStage(models.Model):
    STATUS_CHOICES = [
        ("pending", "待处理"),
        ("in_progress", "进行中"),
        ("completed", "已完成"),
        ("rework", "返工中"),
        ("blocked", "已阻塞"),
    ]

    order = models.ForeignKey(ProductionOrder, related_name="workflow_stages", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="workflow_stages", on_delete=models.CASCADE)
    step_id = models.CharField(max_length=16, choices=ProductionOrder.STEP_CHOICES)
    sequence = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    owner_id = models.CharField(max_length=64, blank=True, default="")
    owner = models.CharField(max_length=80, blank=True, default="")
    planned_date = models.DateField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    conclusion = models.CharField(max_length=255, blank=True, default="")
    detail = models.JSONField(default=dict, blank=True)
    approval_note = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_workflow_stages"
        ordering = ["order_id", "sequence", "id"]
        constraints = [
            models.UniqueConstraint(fields=["order", "product", "step_id"], name="uniq_workflow_scope_step")
        ]
        indexes = [models.Index(fields=["step_id", "status"], name="idx_workflow_step_status")]


class WorkflowRecord(models.Model):
    order = models.ForeignKey(ProductionOrder, related_name="workflow_records", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="workflow_records", on_delete=models.CASCADE)
    split_item = models.ForeignKey(ProductSplitItem, null=True, blank=True, related_name="workflow_records", on_delete=models.SET_NULL)
    step_id = models.CharField(max_length=16, choices=ProductionOrder.STEP_CHOICES)
    action = models.CharField(max_length=48)
    actor_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    note = models.TextField(blank=True, default="")
    before_state = models.JSONField(default=dict, blank=True)
    after_state = models.JSONField(default=dict, blank=True)
    attachments = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_workflow_records"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["order", "step_id", "created_at"], name="idx_wf_record_order"),
            models.Index(fields=["product", "created_at"], name="idx_wf_record_product"),
        ]


class StageExecutionBatch(models.Model):
    STATUS_CHOICES = [
        ("partial", "部分完成"),
        ("completed", "已完成"),
        ("failed", "不合格"),
        ("returned", "已退回"),
    ]

    order = models.ForeignKey(ProductionOrder, related_name="execution_batches", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, related_name="execution_batches", on_delete=models.CASCADE)
    split_item = models.ForeignKey(
        ProductSplitItem,
        null=True,
        blank=True,
        related_name="execution_batches",
        on_delete=models.SET_NULL,
    )
    step_id = models.CharField(max_length=16, choices=ProductionOrder.STEP_CHOICES)
    action = models.CharField(max_length=48)
    sequence = models.PositiveIntegerField(default=1)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    cumulative_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    target_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    unit = models.CharField(max_length=24, default="件")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="partial")
    owner_id = models.CharField(max_length=64, blank=True, default="")
    owner = models.CharField(max_length=128, blank=True, default="")
    supplier = models.CharField(max_length=255, blank=True, default="")
    required_date = models.DateField(null=True, blank=True)
    actual_at = models.DateTimeField(null=True, blank=True)
    conclusion = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(blank=True, default="")
    detail = models.JSONField(default=dict, blank=True)
    attachments = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_stage_execution_batches"
        ordering = ["product_id", "step_id", "action", "sequence", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "step_id", "action", "sequence"],
                condition=models.Q(split_item__isnull=True),
                name="uniq_exec_product_sequence",
            ),
            models.UniqueConstraint(
                fields=["product", "split_item", "step_id", "action", "sequence"],
                condition=models.Q(split_item__isnull=False),
                name="uniq_exec_split_sequence",
            ),
        ]
        indexes = [
            models.Index(fields=["order", "step_id", "created_at"], name="idx_exec_order_step"),
            models.Index(fields=["product", "step_id", "status"], name="idx_exec_product_step"),
        ]
