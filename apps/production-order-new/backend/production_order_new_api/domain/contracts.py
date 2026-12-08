from django.db import models

from .orders import OrderProduct, ProductionOrder


class Contract(models.Model):
    TYPE_CHOICES = [("standard", "标准合同"), ("nonstandard", "非标合同")]
    STATUS_CHOICES = [
        ("draft", "草稿"),
        ("reviewing", "审批中"),
        ("rejected", "已驳回"),
        ("approved", "已通过"),
        ("signed", "已签订"),
        ("void_reviewing", "作废审批中"),
        ("void", "已作废"),
    ]

    order = models.OneToOneField(ProductionOrder, related_name="contract", on_delete=models.CASCADE)
    contract_no = models.CharField(max_length=64, unique=True, null=True, blank=True)
    contract_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default="standard")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="draft")
    signing_unit = models.CharField(max_length=255, blank=True, default="迈杰教育")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    # Snapshot of the selected seller/legal entity.  Keeping this beside the
    # mutable business settings preserves the exact tax and settlement data
    # used by an approved/signed contract.
    signing_unit_profile = models.JSONField(default=dict, blank=True)
    customer_contact = models.CharField(max_length=128, blank=True, default="")
    customer_phone = models.CharField(max_length=64, blank=True, default="")
    customer_address = models.CharField(max_length=500, blank=True, default="")
    project_name = models.CharField(max_length=255, blank=True, default="")
    proposed_sign_date = models.DateField(null=True, blank=True)
    sign_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    total_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    payment_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)
    payment_terms = models.CharField(max_length=500, blank=True, default="")
    payment_plan = models.JSONField(default=dict, blank=True)
    delivery_info = models.JSONField(default=dict, blank=True)
    clauses = models.JSONField(default=dict, blank=True)
    internal_data = models.JSONField(default=dict, blank=True)
    standard_snapshot = models.JSONField(default=dict, blank=True)
    attachments = models.JSONField(default=list, blank=True)
    signed_files = models.JSONField(default=list, blank=True)
    void_reason = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=128, blank=True, default="")
    updated_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_contracts"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["status", "contract_type"], name="idx_contract_status_type"),
            models.Index(fields=["crm_customer_id"], name="idx_contract_crm_customer"),
        ]


class ContractLine(models.Model):
    contract = models.ForeignKey(Contract, related_name="lines", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="contract_lines", on_delete=models.SET_NULL)
    sequence = models.PositiveIntegerField(default=0)
    product_name = models.CharField(max_length=255)
    product_code = models.CharField(max_length=80, blank=True, default="")
    specification = models.CharField(max_length=255, blank=True, default="")
    product_type = models.CharField(max_length=16, choices=OrderProduct.TYPE_CHOICES, default="standard")
    brand = models.CharField(max_length=80, blank=True, default="")
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    unit = models.CharField(max_length=24, default="件")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cost_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField(max_digits=6, decimal_places=2, default=13)
    standard_lead_days = models.PositiveIntegerField(default=0)
    amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    custom_files = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True, default="")
    remark = models.TextField(blank=True, default="")

    class Meta:
        db_table = "production_contract_lines"
        ordering = ["contract_id", "sequence", "id"]


class ContractFee(models.Model):
    contract = models.ForeignKey(Contract, related_name="fees", on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    owner = models.CharField(max_length=32, default="费用暂不确定")
    amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    budget_detail = models.JSONField(default=dict, blank=True)
    note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "production_contract_fees"
        ordering = ["contract_id", "id"]
        constraints = [models.UniqueConstraint(fields=["contract", "name"], name="uniq_contract_fee_name")]


class ContractReview(models.Model):
    KIND_CHOICES = [
        ("contract", "合同审批"),
        ("risk", "风险审批"),
        ("preorder", "预订单审批"),
        ("void", "作废审批"),
    ]
    STATUS_CHOICES = [
        ("draft", "未提交"),
        ("pending", "审批中"),
        ("approved", "已通过"),
        ("rejected", "已驳回"),
        ("cancelled", "已撤回"),
    ]

    contract = models.ForeignKey(Contract, related_name="reviews", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default="contract")
    stage_id = models.CharField(max_length=40, default="contract")
    category = models.CharField(max_length=80, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    reason = models.TextField(blank=True, default="")
    content_snapshot = models.JSONField(default=dict, blank=True)
    submitted_by = models.CharField(max_length=128, blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_contract_reviews"
        ordering = ["-created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["contract", "kind", "stage_id"], name="uniq_contract_review_stage")
        ]
        indexes = [models.Index(fields=["kind", "status"], name="idx_review_kind_status")]


class ContractApprovalLevel(models.Model):
    review = models.ForeignKey(ContractReview, related_name="levels", on_delete=models.CASCADE)
    sequence = models.PositiveSmallIntegerField()
    level_code = models.CharField(max_length=48)
    name = models.CharField(max_length=80)
    approver_description = models.CharField(max_length=255, blank=True, default="")
    approval_mode = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=ContractReview.STATUS_CHOICES, default="pending")
    is_additional = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_contract_approval_levels"
        ordering = ["review_id", "sequence", "id"]
        constraints = [models.UniqueConstraint(fields=["review", "sequence"], name="uniq_review_level_seq")]


class ContractApprovalTask(models.Model):
    STATUS_CHOICES = [
        ("pending", "待审批"),
        ("approved", "已同意"),
        ("rejected", "已驳回"),
        ("cancelled", "已取消"),
    ]

    level = models.ForeignKey(ContractApprovalLevel, related_name="tasks", on_delete=models.CASCADE)
    assignee_role = models.CharField(max_length=48, blank=True, default="")
    assignee_id = models.CharField(max_length=64, blank=True, default="")
    assignee_name = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="pending")
    note = models.TextField(blank=True, default="")
    action_by = models.CharField(max_length=128, blank=True, default="")
    action_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_contract_approval_tasks"
        ordering = ["level_id", "id"]
        indexes = [models.Index(fields=["status", "assignee_id"], name="idx_approval_task_assignee")]
