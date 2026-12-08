import uuid
from django.db import models


class ExpenseClaim(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_APPROVING = "approving"
    STATUS_FINANCE = "finance"
    STATUS_PAYMENT = "payment"
    STATUS_RETURNED = "returned"
    STATUS_COMPLETED = "completed"
    STATUS_PAID = "paid"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "待提交"),
        (STATUS_APPROVING, "审批中"),
        (STATUS_FINANCE, "财务审核中"),
        (STATUS_PAYMENT, "付款确认中"),
        (STATUS_RETURNED, "退回待修改"),
        (STATUS_COMPLETED, "已完成"),
        (STATUS_PAID, "已付款"),
    ]

    client_key = models.CharField(max_length=80)
    claim_number = models.CharField(max_length=32, unique=True)
    applicant_id = models.CharField(max_length=64, db_index=True)
    applicant_name = models.CharField(max_length=128)
    department = models.CharField(max_length=128, blank=True, default="")
    department_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    revision = models.PositiveBigIntegerField(default=1)
    submission_round = models.PositiveIntegerField(default=0)
    company = models.CharField(max_length=255)
    company_id = models.CharField(max_length=128, blank=True, default="")
    bearer = models.CharField(max_length=128)
    bearer_id = models.CharField(max_length=64, blank=True, default="")
    bearer_department = models.CharField(max_length=128)
    bearer_department_id = models.CharField(max_length=128, blank=True, default="")
    recipient = models.CharField(max_length=128)
    recipient_id = models.CharField(max_length=64, blank=True, default="")
    recipients = models.JSONField(default=list, blank=True)
    matter_groups = models.JSONField(default=list, blank=True)
    reason = models.CharField(max_length=80)
    note = models.CharField(max_length=200, blank=True, default="")
    travel_days = models.PositiveIntegerField(default=1)
    expense_start_date = models.DateField(null=True, blank=True)
    expense_end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    current_node = models.CharField(max_length=64, blank=True, default="等待申请人提交")
    node_hint = models.CharField(max_length=128, blank=True, default="待提交")
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deductible_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    invoice_count = models.PositiveIntegerField(default=0)
    submitted_at = models.DateTimeField(null=True, blank=True)
    workflow_snapshot = models.JSONField(default=list, blank=True)
    workflow_index = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "maijie_expense_claims"
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["applicant_id", "client_key"], name="uniq_expense_applicant_client_key"),
            models.CheckConstraint(condition=models.Q(total_amount__gte=0), name="expense_claim_amount_non_negative"),
            models.CheckConstraint(condition=models.Q(deductible_tax__gte=0), name="expense_claim_tax_non_negative"),
        ]
        indexes = [
            models.Index(fields=["applicant_id", "status"], name="idx_expense_owner_status"),
            models.Index(fields=["status", "updated_at"], name="idx_expense_status_updated"),
        ]


class ExpenseClaimCcRecord(models.Model):
    claim = models.ForeignKey(ExpenseClaim, related_name="cc_records", on_delete=models.CASCADE)
    node_id = models.CharField(max_length=64)
    submission_round = models.PositiveIntegerField(default=0)
    node_name = models.CharField(max_length=128)
    recipient_id = models.CharField(max_length=64, db_index=True)
    recipient_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "maijie_expense_claim_cc_records"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["claim", "node_id", "recipient_id", "submission_round"], name="uniq_expense_claim_cc_round"),
        ]
        indexes = [
            models.Index(fields=["recipient_id", "read_at"], name="idx_expense_cc_recipient_read"),
        ]


class ExpenseItem(models.Model):
    CASH_SUBJECT_CHOICES = [("cash", "现金"), ("mj-cmb", "MJ-CMB")]
    ATTRIBUTION_CHOICES = [("department", "部门费用"), ("after_sales", "售后费用"), ("project", "项目费用")]
    claim = models.ForeignKey(ExpenseClaim, related_name="items", on_delete=models.CASCADE)
    stable_id = models.CharField(max_length=80, default=uuid.uuid4)
    sort_order = models.PositiveIntegerField(default=0)
    matter_group_id = models.CharField(max_length=80, blank=True, default="")
    category = models.CharField(max_length=64)
    expense_date = models.DateField(null=True, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    buyer_name = models.CharField(max_length=255, blank=True, default="")
    expense_attribution = models.CharField(max_length=24, choices=ATTRIBUTION_CHOICES, blank=True, default="")
    crm_project_id = models.CharField(max_length=64, blank=True, default="")
    crm_project_name = models.CharField(max_length=255, blank=True, default="")
    cash_subject = models.CharField(max_length=12, choices=CASH_SUBJECT_CHOICES, blank=True, default="")
    accounting_subject = models.CharField(max_length=255, blank=True, default="")
    description = models.CharField(max_length=255, blank=True, default="")
    remark = models.CharField(max_length=500, blank=True, default="")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    invoice_type = models.CharField(max_length=64, blank=True, default="")
    invoice_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    amount_without_tax = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, default=None)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, default=None)
    deductible_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    invoice_no = models.CharField(max_length=128, blank=True, default="")
    recognition_data = models.JSONField(default=dict, blank=True)
    requires_invoice = models.BooleanField(default=True)
    origin = models.CharField(max_length=255, blank=True, default="")
    destination = models.CharField(max_length=255, blank=True, default="")
    distance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    mileage_rate = models.DecimalField(max_digits=8, decimal_places=2, default=0.45)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "maijie_expense_items"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["claim", "stable_id"], name="uniq_expense_stable_item"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="expense_item_amount_non_negative"),
            models.CheckConstraint(condition=models.Q(invoice_amount__gte=0), name="expense_item_invoice_amount_non_negative"),
            models.CheckConstraint(condition=models.Q(amount_without_tax__gte=0), name="expense_item_untaxed_non_negative"),
            models.CheckConstraint(condition=models.Q(tax_amount__gte=0), name="expense_item_tax_non_negative"),
            models.CheckConstraint(condition=models.Q(deductible_tax__gte=0), name="expense_item_deductible_tax_non_negative"),
        ]


def expense_attachment_path(instance, filename):
    safe_name = str(filename or "attachment").replace("/", "_").replace("\\", "_")[-180:]
    return f"expense/{instance.item.claim_id}/{instance.item_id}/{instance.kind}/{safe_name}"


class ExpenseAttachment(models.Model):
    KIND_RECEIPT = "receipt"
    KIND_SUPPLEMENT = "supplement"
    KIND_ROUTE = "route"
    KIND_CHOICES = [
        (KIND_RECEIPT, "原始票据"),
        (KIND_SUPPLEMENT, "补充附件"),
        (KIND_ROUTE, "路线截图"),
    ]

    item = models.ForeignKey(ExpenseItem, related_name="attachments", on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    file = models.FileField(upload_to=expense_attachment_path, max_length=500)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128, blank=True, default="application/octet-stream")
    size = models.PositiveBigIntegerField(default=0)
    uploaded_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maijie_expense_attachments"
        ordering = ["id"]
        indexes = [models.Index(fields=["item", "kind"], name="idx_expense_attachment_kind")]


class ExpenseApprovalAction(models.Model):
    ACTION_SUBMIT = "submit"
    ACTION_APPROVE = "approve"
    ACTION_RETURN = "return"
    ACTION_WITHDRAW = "withdraw"
    ACTION_ADD_APPROVER = "add_approver"
    ACTION_EDIT_ITEM = "edit_item"
    ACTION_EDIT_BASIC = "edit_basic"
    ACTION_CHOICES = [
        (ACTION_SUBMIT, "提交"),
        (ACTION_APPROVE, "通过"),
        (ACTION_RETURN, "退回"),
        (ACTION_WITHDRAW, "撤回"),
        (ACTION_ADD_APPROVER, "加签"),
        (ACTION_EDIT_ITEM, "修改费用"),
        (ACTION_EDIT_BASIC, "修改基本信息"),
    ]

    claim = models.ForeignKey(ExpenseClaim, related_name="approval_actions", on_delete=models.CASCADE)
    node = models.CharField(max_length=64)
    node_id = models.CharField(max_length=80, blank=True, default="")
    submission_round = models.PositiveIntegerField(default=0)
    operation_key = models.CharField(max_length=80, blank=True, default="")
    request_digest = models.CharField(max_length=64, blank=True, default="")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=128)
    note = models.CharField(max_length=1000, blank=True, default="")
    checklist = models.JSONField(default=list, blank=True)
    return_items = models.JSONField(default=list, blank=True)
    return_target = models.JSONField(default=dict, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maijie_expense_approval_actions"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["claim", "created_at"], name="idx_expense_action_claim")]
        constraints = [models.UniqueConstraint(fields=["claim", "operation_key"], condition=~models.Q(operation_key=""), name="uniq_expense_operation")]


class ExpenseItemReview(models.Model):
    """Append-only review/revocation audit, scoped to a workflow node and round."""
    claim = models.ForeignKey(ExpenseClaim, related_name="item_reviews", on_delete=models.CASCADE)
    item = models.ForeignKey(ExpenseItem, related_name="review_events", on_delete=models.CASCADE)
    node_id = models.CharField(max_length=80)
    node_name = models.CharField(max_length=128)
    submission_round = models.PositiveIntegerField()
    claim_revision = models.PositiveBigIntegerField()
    item_updated_at = models.DateTimeField()
    reviewed = models.BooleanField()
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=128)
    actor_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=128)
    operation_key = models.CharField(max_length=80)
    request_digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maijie_expense_item_reviews"
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["claim", "operation_key"], name="uniq_expense_item_review_op")]
        indexes = [models.Index(fields=["claim", "submission_round", "node_id"], name="idx_expense_item_review_scope")]


class ExpenseInvoiceReservation(models.Model):
    invoice_key = models.CharField(max_length=160, unique=True)
    claim = models.ForeignKey(ExpenseClaim, related_name="invoice_reservations", on_delete=models.CASCADE)

    class Meta:
        db_table = "maijie_expense_invoice_reservations"


def payment_proof_path(instance, filename):
    extension = str(filename).rsplit(".", 1)[-1].lower()
    return f"expense/{instance.claim_id}/payment/{uuid.uuid4().hex}.{extension}"


class ExpensePaymentRecord(models.Model):
    claim = models.OneToOneField(ExpenseClaim, related_name="payment_record", on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_date = models.DateField()
    reference = models.CharField(max_length=128)
    settlement_method = models.CharField(max_length=16, default="personal")
    proof = models.FileField(upload_to=payment_proof_path, max_length=500)
    proof_name = models.CharField(max_length=255)
    proof_type = models.CharField(max_length=128)
    actor_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "maijie_expense_payments"
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="expense_payment_amount_positive")]


class ExpenseRoleAssignment(models.Model):
    ROLE_ADMIN = "admin"
    ROLE_APPLICANT = "applicant"
    ROLE_APPROVER = "approver"
    ROLE_FINANCE = "finance"
    ROLE_CC = "cc"
    ROLE_CHOICES = [
        (ROLE_ADMIN, "管理员"),
        (ROLE_APPLICANT, "申报人"),
        (ROLE_APPROVER, "审批人"),
        (ROLE_FINANCE, "财务"),
        (ROLE_CC, "抄送人"),
    ]

    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=128, blank=True, default="")
    department = models.CharField(max_length=128, blank=True, default="")
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "maijie_expense_role_assignments"
        ordering = ["user_name", "user_id", "role"]
        constraints = [models.UniqueConstraint(fields=["user_id", "role"], name="uniq_expense_user_role")]


class ExpenseRoleRule(models.Model):
    SCOPE_ALL_EMPLOYEES = "allEmployees"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"
    SCOPE_CHOICES = [
        (SCOPE_ALL_EMPLOYEES, "全体员工"),
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "人员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除人员"),
    ]

    role = models.CharField(max_length=16, choices=ExpenseRoleAssignment.ROLE_CHOICES)
    scope_type = models.CharField(max_length=24, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=128)
    target_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "maijie_expense_role_rules"
        ordering = ["role", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(fields=["role", "scope_type", "target_id"], name="uniq_expense_role_rule"),
        ]


class ExpenseConfiguration(models.Model):
    key = models.CharField(max_length=64, unique=True)
    data = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=1)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "maijie_expense_configurations"
        ordering = ["key"]
