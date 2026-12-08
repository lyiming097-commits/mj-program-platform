from django.db import models
from .domain.opportunity_workflow import OpportunityWorkflow, OpportunityWorkflowEvent


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "管理员权限"),
        ("handler", "商务人员"),
        ("sales", "销售人员"),
    ]
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "成员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除成员"),
    ]

    permission = models.CharField(max_length=16, choices=PERMISSION_CHOICES)
    scope_type = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission", "scope_type", "target_id"],
                name="uniq_app_perm_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission", "scope_type"], name="idx_app_perm_scope"),
        ]


class AppBusinessRoleAssignment(models.Model):
    ROLE_CHOICES = [
        ("sales", "销售人员"),
        ("handler", "经办人员"),
        ("production", "生产主管"),
        ("finance", "财务人员"),
        ("manager", "管理人员"),
    ]

    employee_id = models.CharField(max_length=64)
    employee_name = models.CharField(max_length=128)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_app_business_roles"
        ordering = ["role", "employee_name", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee_id", "role"], name="uniq_po_employee_role"),
        ]
        indexes = [models.Index(fields=["employee_id", "role"], name="idx_po_employee_role")]


class AppBusinessRoleAudit(models.Model):
    actor_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    before_state = models.JSONField(default=list, blank=True)
    after_state = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_app_business_role_audits"
        ordering = ["-created_at", "-id"]


class AppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_configuration_revisions"
        ordering = ["key"]


class AppExampleRecord(models.Model):
    searchable_choice = models.CharField(max_length=64)
    single_choice = models.CharField(max_length=64)
    search_text = models.CharField(max_length=255)
    date_field = models.DateField(null=True, blank=True)
    multi_choices = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    deleted_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "app_example_records"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["searchable_choice"], name="idx_app_ex_search"),
            models.Index(fields=["single_choice"], name="idx_app_ex_single"),
            models.Index(fields=["deleted_at"], name="idx_app_ex_deleted"),
        ]


class AppExampleHistory(models.Model):
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_RESTORE = "restore"

    ACTION_CHOICES = [
        (ACTION_UPDATE, "编辑"),
        (ACTION_DELETE, "删除"),
        (ACTION_RESTORE, "恢复"),
    ]

    record = models.ForeignKey(
        AppExampleRecord,
        null=True,
        blank=True,
        related_name="history_entries",
        on_delete=models.SET_NULL,
    )
    record_display = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor = models.CharField(max_length=128, blank=True, default="")
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_example_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["action"], name="idx_app_hist_action"),
            models.Index(fields=["record", "created_at"], name="idx_app_hist_record"),
        ]


class WorkspaceDocument(models.Model):
    """Versioned shared state for the production-order workflow application."""

    key = models.CharField(max_length=64, unique=True, default="default")
    schema_version = models.PositiveIntegerField(default=1)
    revision = models.PositiveBigIntegerField(default=1)
    data = models.JSONField(default=dict)
    updated_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_order_workspace_documents"
        ordering = ["key"]


# Django imports this module during App initialization. Domain models live in
# focused modules but are re-exported here so migrations and existing scaffold
# imports continue to work through production_order_new_api.models.
from .domain.contract_register import ContractRegister, ContractRegisterAttachment  # noqa: E402,F401
from .domain import (  # noqa: E402,F401
    BonusSettlement,
    BonusSettlementItem,
    BusinessSetting,
    Contract,
    ContractApprovalLevel,
    ContractApprovalTask,
    ContractFee,
    ContractLine,
    ContractReview,
    CrmOpportunityControl,
    CrmOpportunityOrderAllocation,
    Expense,
    ExpenseAllocation,
    FinanceAttachment,
    FinanceTask,
    FinanceTaskItem,
    OrderProduct,
    PaymentAllocation,
    PaymentReceipt,
    ProductSplitItem,
    ProductionOrder,
    SalesExpenseAllocation,
    SalesExpenseRecord,
    SalesInvoiceAllocation,
    SalesInvoiceRecord,
    SalesOrderLine,
    SalesOrderRecord,
    SalesPaymentAllocation,
    SalesPaymentRecord,
    SalesRecordAttachment,
    SalesShipmentLine,
    SalesShipmentRecord,
    Shipment,
    ShipmentAttachment,
    ShipmentItem,
    ShipmentRevision,
    StageExecutionBatch,
    UrgeTask,
    WorkflowStage,
    WorkflowRecord,
    WorkshopFault,
    WorkshopReservation,
    WorkshopResource,
    WorkshopTask,
)

from .procurement_bridge.models import *  # noqa: F401,F403,E402
