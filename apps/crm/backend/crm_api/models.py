from django.db import models
from django.contrib.postgres.indexes import GinIndex
from django.utils import timezone
import uuid

from .workbench_borrowing_models import CrmBorrowingApplication, CrmBorrowingOrder


class CrmQaCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    sort_order = models.PositiveIntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "crm_qa_categories"
        ordering = ["sort_order", "id"]


class CrmQaAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    storage_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128, default="application/octet-stream")
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_qa_attachments"


class CrmQaMaterial(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=500)
    category = models.ForeignKey(CrmQaCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="materials")
    summary = models.TextField(blank=True, default="")
    content = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    attachment = models.ForeignKey(CrmQaAttachment, null=True, blank=True, on_delete=models.PROTECT, related_name="materials")
    created_by = models.CharField(max_length=64)
    created_by_name = models.CharField(max_length=128, blank=True, default="")
    updated_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    revision = models.PositiveIntegerField(default=1)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        db_table = "crm_qa_materials"
        ordering = ["-updated_at", "-id"]


class CrmQuestionAnswer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question = models.CharField(max_length=500)
    description = models.TextField(blank=True, default="")
    category = models.ForeignKey(CrmQaCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="questions")
    attachments = models.ManyToManyField(CrmQaAttachment, blank=True, related_name="questions")
    satisfaction = models.CharField(max_length=16, blank=True, default="")
    is_typical = models.BooleanField(default=False, db_index=True)
    typical_title = models.CharField(max_length=500, blank=True, default="")
    answer = models.TextField(blank=True, default="")
    assigned_to = models.CharField(max_length=64, blank=True, default="", db_index=True)
    assigned_to_name = models.CharField(max_length=128, blank=True, default="")
    created_by_name = models.CharField(max_length=128, blank=True, default="")
    answered_by = models.CharField(max_length=64, blank=True, default="")
    answered_by_name = models.CharField(max_length=128, blank=True, default="")
    answered_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    revision = models.PositiveIntegerField(default=1)
    is_deleted = models.BooleanField(default=False)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    updated_by_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_question_answers"
        ordering = ["sort_order", "created_at", "id"]
        indexes = [models.Index(fields=["is_deleted", "sort_order"], name="idx_crm_qa_order")]


class CrmQuestionAnswerComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    question_answer = models.ForeignKey(CrmQuestionAnswer, on_delete=models.CASCADE, related_name="comments")
    body = models.TextField()
    body_html = models.TextField(blank=True, default="")
    sources = models.ManyToManyField(CrmQaMaterial, blank=True, related_name="citing_comments")
    is_pinned = models.BooleanField(default=False)
    pinned_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64)
    created_by_name = models.CharField(max_length=128, blank=True, default="")
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_question_answer_comments"
        ordering = ["-is_pinned", "-pinned_at", "-created_at", "-id"]
        indexes = [models.Index(fields=["question_answer", "is_deleted", "-is_pinned", "-pinned_at", "-created_at", "-id"], name="idx_crm_qa_reply_order")]


class Department(models.Model):
    dept_id = models.BigIntegerField(primary_key=True)
    name = models.CharField(max_length=255)
    manager_user_id = models.CharField(max_length=64, blank=True, default="")
    parent_dept_id = models.BigIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organization_departments"
        ordering = ["dept_id"]


class Employee(models.Model):
    STATUS_ACTIVE = "在职"
    STATUS_INACTIVE = "离职"
    ACCOUNT_ENABLED = "启用"
    ACCOUNT_DISABLED = "禁用"

    STATUS_CHOICES = [
        (STATUS_ACTIVE, STATUS_ACTIVE),
        (STATUS_INACTIVE, STATUS_INACTIVE),
    ]
    ACCOUNT_STATUS_CHOICES = [
        (ACCOUNT_ENABLED, ACCOUNT_ENABLED),
        (ACCOUNT_DISABLED, ACCOUNT_DISABLED),
    ]

    user_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    pinyin = models.TextField(blank=True, default="")
    pinyin_initials = models.TextField(blank=True, default="")
    avatar_url = models.TextField(blank=True, default="")
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    account_status = models.CharField(
        max_length=8,
        choices=ACCOUNT_STATUS_CHOICES,
        default=ACCOUNT_ENABLED,
    )
    handover_user_id = models.CharField(max_length=64, blank=True, default="")
    auth_version = models.PositiveIntegerField(default=1)
    create_time = models.DateTimeField(null=True, blank=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organization_employees"
        ordering = ["user_id"]


class DepartmentEmployee(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        db_column="department_id",
        related_name="department_employees",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="department_employees",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "organization_department_employees"
        constraints = [
            models.UniqueConstraint(
                fields=["department", "employee"],
                name="uniq_department_employee",
            ),
        ]
        ordering = ["department_id", "employee_id"]


class CrmPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    PERMISSION_USER = "user"
    PERMISSION_ATTENDANCE = "attendance"
    PERMISSION_OPPORTUNITY = "opportunity"
    PERMISSION_SOLUTION = "solution"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "CRM管理员"),
        (PERMISSION_USER, "CRM销售管理"),
        (PERMISSION_ATTENDANCE, "考勤管理设置"),
        (PERMISSION_OPPORTUNITY, "商机客户跟踪管理设置"),
        (PERMISSION_SOLUTION, "方案人员"),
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
        db_table = "crm_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission", "scope_type", "target_id"],
                name="uniq_crm_permission_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission", "scope_type"], name="idx_crm_perm_scope"),
        ]


class CrmSalesOrgSetting(models.Model):
    setting_key = models.CharField(max_length=64, unique=True, default="default")
    items = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_sales_org_settings"
        ordering = ["setting_key"]


class LegacyCompanyEntity(models.Model):
    """Retired source table retained only for the audited platform import.

    Runtime company queries and edits must use Auth platform APIs.
    """

    category = models.CharField(max_length=64)
    company_name = models.CharField(max_length=255)
    tax_number = models.CharField(max_length=64, unique=True)
    bank_name = models.CharField(max_length=255)
    bank_account = models.CharField(max_length=64)
    address = models.CharField(max_length=512)
    phone = models.CharField(max_length=64)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_company_entities"
        ordering = ["id"]


class CrmOtherBusinessYear(models.Model):
    BUSINESS_TYPE_OTHER = "other"
    BUSINESS_TYPE_NON_FUNNEL = "non_funnel"
    BUSINESS_TYPE_CHOICES = (
        (BUSINESS_TYPE_OTHER, "其他业务"),
        (BUSINESS_TYPE_NON_FUNNEL, "非漏斗业务"),
    )

    business_type = models.CharField(
        max_length=32,
        choices=BUSINESS_TYPE_CHOICES,
        default=BUSINESS_TYPE_OTHER,
    )
    year = models.PositiveSmallIntegerField()
    month_01_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_02_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_03_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_04_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_05_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_06_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_07_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_08_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_09_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_10_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_11_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_12_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    attachment_name = models.CharField(max_length=255, blank=True, default="")
    attachment_path = models.TextField(blank=True, default="")
    attachment_size = models.PositiveBigIntegerField(default=0)
    attachment_content_type = models.CharField(max_length=128, blank=True, default="")
    attachment_uploaded_at = models.DateTimeField(null=True, blank=True)
    attachment_uploaded_by = models.CharField(max_length=64, blank=True, default="")
    revision = models.PositiveBigIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_other_business_years"
        ordering = ["business_type", "-year"]
        constraints = [
            models.UniqueConstraint(
                fields=["business_type", "year"],
                name="uniq_crm_other_business_type_year",
            ),
        ]


class CrmOtherBusinessContributorYear(models.Model):
    business_type = models.CharField(
        max_length=32,
        choices=CrmOtherBusinessYear.BUSINESS_TYPE_CHOICES,
        default=CrmOtherBusinessYear.BUSINESS_TYPE_OTHER,
    )
    year = models.PositiveSmallIntegerField()
    employee = models.ForeignKey(
        Employee,
        on_delete=models.PROTECT,
        db_column="employee_id",
        related_name="crm_other_business_years",
    )
    month_01_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_02_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_03_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_04_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_05_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_06_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_07_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_08_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_09_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_10_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_11_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    month_12_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    revision = models.PositiveBigIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_other_business_contributor_years"
        ordering = ["business_type", "-year", "employee_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["business_type", "year", "employee"],
                name="uniq_crm_other_business_contributor_year",
            ),
        ]


class CrmSalesDepartmentIdentity(models.Model):
    department_key = models.CharField(max_length=96, primary_key=True)
    department_id = models.PositiveBigIntegerField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_sales_department_identities"
        ordering = ["department_id"]


class CrmConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_configuration_revisions"
        ordering = ["key"]


class CrmBusinessSettingVersion(models.Model):
    key = models.CharField(max_length=64)
    revision = models.PositiveBigIntegerField()
    settings = models.JSONField(default=dict)
    reason = models.CharField(max_length=500, blank=True, default="")
    updated_by = models.CharField(max_length=64)
    updated_by_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_business_setting_versions"
        ordering = ["-revision"]
        constraints = [models.UniqueConstraint(fields=["key", "revision"], name="uniq_crm_business_setting_revision")]


class CrmOrganizationSyncState(models.Model):
    AUTH_STATE_KEY = "auth-organization"

    state_key = models.CharField(max_length=64, unique=True, default=AUTH_STATE_KEY)
    org_revision = models.PositiveBigIntegerField(default=0)
    synced_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_organization_sync_states"
        ordering = ["state_key"]


class CrmSalesDepartureHandoverPlan(models.Model):
    STATE_READY = "ready"
    STATE_PENDING = "pending"
    STATE_COMPLETED = "completed"
    STATE_ATTENTION = "attention"
    STATE_CHOICES = [
        (STATE_READY, "已预设"),
        (STATE_PENDING, "待交接"),
        (STATE_COMPLETED, "已交接"),
        (STATE_ATTENTION, "需处理"),
    ]

    employee_user_id = models.CharField(max_length=64, primary_key=True)
    employee_name = models.CharField(max_length=255, blank=True, default="")
    leader_user_id = models.CharField(max_length=64, blank=True, default="")
    leader_name = models.CharField(max_length=255, blank=True, default="")
    department_ids = models.JSONField(default=list, blank=True)
    department_names = models.JSONField(default=list, blank=True)
    state = models.CharField(max_length=16, choices=STATE_CHOICES, default=STATE_READY, db_index=True)
    reason = models.TextField(blank=True, default="")
    opportunity_count = models.PositiveIntegerField(default=0)
    active_opportunity_count = models.PositiveIntegerField(default=0)
    deleted_opportunity_count = models.PositiveIntegerField(default=0)
    handover_counts = models.JSONField(default=dict, blank=True)
    departure_detected_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_sales_departure_handover_plans"
        ordering = ["state", "employee_name", "employee_user_id"]
        indexes = [
            models.Index(fields=["state", "updated_at"], name="idx_crm_depart_plan_state"),
        ]


class CrmAdministrativeRegionSnapshot(models.Model):
    source = models.CharField(max_length=32, primary_key=True, default="auth")
    revision = models.CharField(max_length=128, blank=True, default="")
    items = models.JSONField(default=list)
    fetched_at = models.DateTimeField(null=True)
    checked_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "crm_administrative_region_snapshots"


class RegionReferencedModel(models.Model):
    district = models.CharField(max_length=64, blank=True, default="")
    province_code = models.CharField(max_length=6, blank=True, default="", db_index=True)
    city_code = models.CharField(max_length=6, blank=True, default="")
    district_code = models.CharField(max_length=6, blank=True, default="")
    region_revision = models.CharField(max_length=128, blank=True, default="")
    REGION_NAME_FIELDS = ("province", "city", "district")

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        from .crm.region_directory import bind_model_regions
        fields = bind_model_regions(self, kwargs.get("update_fields"))
        if fields is not None:
            kwargs["update_fields"] = fields
        return super().save(*args, **kwargs)


class CrmCustomer(RegionReferencedModel):
    customer_id = models.CharField(max_length=64, primary_key=True)
    address_scope = models.CharField(max_length=16, default="domestic", db_default="domestic", choices=[("domestic", "国内"), ("overseas", "国外")])
    country_code = models.CharField(max_length=2, blank=True, default="", db_default="")
    country_name = models.CharField(max_length=128, blank=True, default="", db_default="")
    country_revision = models.CharField(max_length=128, blank=True, default="", db_default="")
    name = models.CharField(max_length=255)
    tax_number = models.CharField(max_length=64, blank=True, default="")
    bank_name = models.CharField(max_length=255, blank=True, default="")
    bank_account = models.CharField(max_length=64, blank=True, default="")
    business_address = models.TextField(blank=True, default="")
    business_phone = models.CharField(max_length=64, blank=True, default="")
    business_info_locked = models.BooleanField(default=False)
    business_info_locked_at = models.DateTimeField(null=True, blank=True)
    business_info_locked_by = models.CharField(max_length=64, blank=True, default="")
    business_info_locked_by_name = models.CharField(max_length=128, blank=True, default="")
    industry = models.CharField(max_length=64, blank=True, default="")
    category_level1 = models.CharField(max_length=128, blank=True, default="")
    category_level2 = models.CharField(max_length=128, blank=True, default="")
    category_level1_id = models.CharField(max_length=64, blank=True, default="")
    category_level2_id = models.CharField(max_length=64, blank=True, default="")
    province = models.CharField(max_length=64, blank=True, default="")
    city = models.CharField(max_length=64, blank=True, default="")
    address = models.TextField(blank=True, default="")
    contact = models.CharField(max_length=128, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    level = models.CharField(max_length=32, blank=True, default="")
    remark = models.TextField(blank=True, default="")
    follow_status = models.CharField(max_length=64, blank=True, default="")
    last_follow_time = models.CharField(max_length=32, blank=True, default="")
    last_visit_date = models.CharField(max_length=32, blank=True, default="")
    historical_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    current_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    this_year_revenue = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    opportunity_count = models.PositiveIntegerField(default=0)
    owner = models.CharField(max_length=128, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    participants = models.JSONField(default=list, blank=True)
    participant_user_ids = models.JSONField(default=list, blank=True)
    historical_personnel = models.JSONField(default=list, blank=True)
    location = models.JSONField(default=dict, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        from .crm.customer_personnel import ensure_customer_owner_participant
        fields = kwargs.get("update_fields")
        if fields is None or set(fields) & {"owner", "owner_user_id", "participants", "participant_user_ids"}:
            if ensure_customer_owner_participant(self) and fields is not None:
                kwargs["update_fields"] = set(fields) | {"participants", "participant_user_ids"}
        return super().save(*args, **kwargs)

    class Meta:
        db_table = "crm_customers"
        ordering = ["-updated_at", "customer_id"]
        indexes = [
            models.Index(fields=["deleted_at"], name="idx_crm_customer_deleted"),
            models.Index(fields=["owner_user_id"], name="idx_crm_customer_owner_uid"),
            models.Index(fields=["deleted_at", "updated_at"], name="idx_crm_customer_del_upd"),
            models.Index(fields=["deleted_at", "owner_user_id"], name="idx_crm_customer_del_owner"),
            models.Index(fields=["deleted_at", "province", "city"], name="idx_crm_customer_del_geo"),
            models.Index(fields=["deleted_at", "level"], name="idx_crm_customer_del_level"),
        ]


class CrmCustomerCompletionNotice(models.Model):
    customer = models.ForeignKey(CrmCustomer, on_delete=models.CASCADE, related_name="completion_notices")
    stage = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=16, choices=[("owner", "业务员提醒"), ("leader", "组长督办")])
    recipient_user_id = models.CharField(max_length=64)
    message_request_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=20, default="pending")
    error_code = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    checked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "crm_customer_completion_notices"
        constraints = [models.UniqueConstraint(fields=["customer", "stage", "kind", "recipient_user_id"],
            name="crm_completion_notice_unique")]


class CrmCustomerPortrait(models.Model):
    customer = models.OneToOneField(CrmCustomer, on_delete=models.CASCADE, related_name="portrait_record", primary_key=True)
    data = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_portraits"


class CrmCustomerPortraitAttachment(models.Model):
    attachment_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    portrait = models.ForeignKey(CrmCustomerPortrait, on_delete=models.CASCADE, related_name="attachments")
    product_key = models.CharField(max_length=128)
    file = models.FileField(upload_to="crm/customer_portraits/%Y/%m/")
    name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128, blank=True, default="")
    size = models.PositiveBigIntegerField(default=0)
    uploaded_by = models.CharField(max_length=64, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_customer_portrait_attachments"
        ordering = ["uploaded_at", "attachment_id"]


class CrmCustomerRegistryProfile(models.Model):
    """Identity metadata for CrmCustomer.name; never a second customer name."""
    customer = models.OneToOneField(CrmCustomer, on_delete=models.CASCADE, related_name="registry_profile", primary_key=True)
    source = models.CharField(max_length=16, default="registry", choices=[("registry", "工商客户"), ("manual", "自拟客户")])
    credit_no = models.CharField(max_length=18, blank=True, default="")
    verification_status = models.CharField(max_length=16, default="unverified")
    query_request_id = models.CharField(max_length=36, blank=True, default="")
    verified_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_registry_profiles"
        constraints = [models.UniqueConstraint(fields=["credit_no"], condition=~models.Q(credit_no=""), name="crm_registry_credit_unique")]


class CrmCustomerRegistryRun(models.Model):
    """Frozen, resumable maintenance batch; never reorders survivors after writes."""
    run_id = models.CharField(max_length=64, primary_key=True)
    paid_limit = models.PositiveIntegerField(default=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_customer_registry_runs"


class CrmCustomerRegistryLookup(models.Model):
    """A durable UUID is allocated before a paid request, once per exact keyword."""
    keyword = models.CharField(max_length=200, unique=True)
    request_id = models.UUIDField(unique=True)
    run = models.ForeignKey(CrmCustomerRegistryRun, on_delete=models.PROTECT)
    status = models.CharField(max_length=24, default="pending")
    attempted_at = models.DateTimeField(null=True)
    result = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_registry_lookups"


class CrmCustomerRegistryRunItem(models.Model):
    run = models.ForeignKey(CrmCustomerRegistryRun, on_delete=models.PROTECT)
    customer = models.ForeignKey(CrmCustomer, on_delete=models.PROTECT)
    original = models.JSONField(default=dict)
    profile_before = models.JSONField(null=True)
    lookup = models.ForeignKey(CrmCustomerRegistryLookup, null=True, on_delete=models.PROTECT, related_name="run_items")
    status = models.CharField(max_length=24, default="pending")
    match = models.JSONField(default=dict)
    outcome = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_registry_run_items"
        constraints = [models.UniqueConstraint(fields=["run", "customer"], name="crm_registry_run_customer_once")]


class CrmCustomerMergeAlias(models.Model):
    """Retain former customer IDs and a reversible audit of reviewed merges."""

    source = models.OneToOneField(CrmCustomer, primary_key=True, on_delete=models.PROTECT, related_name="merge_alias")
    target = models.ForeignKey(CrmCustomer, on_delete=models.PROTECT, related_name="merged_customers")
    batch_id = models.CharField(max_length=64, db_index=True)
    audit = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_customer_merge_aliases"
        constraints = [models.CheckConstraint(condition=~models.Q(source=models.F("target")), name="crm_customer_merge_not_self")]


class CrmCustomerNameKey(models.Model):
    normalized_name = models.CharField(max_length=255, primary_key=True)
    customer = models.OneToOneField(
        CrmCustomer,
        on_delete=models.CASCADE,
        db_column="customer_id",
        related_name="name_key",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_name_keys"
        ordering = ["normalized_name"]


class CrmCustomerCategory(models.Model):
    category_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=128)
    description = models.CharField(max_length=255, blank=True, default="")
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_column="parent_id",
        related_name="children",
    )
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_customer_categories"
        ordering = ["sort_order", "created_at", "category_id"]
        indexes = [
            models.Index(fields=["parent", "sort_order"], name="idx_crm_cust_cat_parent"),
            models.Index(fields=["sort_order", "category_id"], name="idx_crm_cust_cat_order"),
        ]


class CrmHistoryLog(models.Model):
    MODULE_CUSTOMER = "customer"
    MODULE_VISIT = "visit"
    MODULE_OPPORTUNITY = "opportunity"
    MODULE_COMPANY_ENTITY = "company_entity"

    MODULE_CHOICES = [
        (MODULE_CUSTOMER, "客户管理"),
        (MODULE_VISIT, "拜访管理"),
        (MODULE_OPPORTUNITY, "商机管理"),
        ("sales_territory", "区域分配"),
    ]

    module = models.CharField(max_length=32, choices=MODULE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=64, blank=True, default="")
    summary = models.TextField(blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_history_logs"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["module", "target_id", "-created_at"], name="idx_crm_history_target"),
        ]


class ActiveCustomerContactManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class CrmCustomerContact(models.Model):
    contact_id = models.CharField(max_length=64, primary_key=True)
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.CASCADE,
        db_column="customer_id",
        related_name="contacts",
    )
    name = models.CharField(max_length=128)
    phone = models.CharField(max_length=64, blank=True, default="")
    wechat = models.CharField(max_length=128, blank=True, default="")
    position = models.CharField(max_length=128, blank=True, default="")
    remark = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ActiveCustomerContactManager()
    all_objects = models.Manager()

    class Meta:
        db_table = "crm_customer_contacts"
        ordering = ["sort_order", "contact_id"]


class CrmVisit(RegionReferencedModel):
    visit_id = models.CharField(max_length=64, primary_key=True)
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="customer_id",
        related_name="visits",
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    visitor = models.CharField(max_length=128)
    visitor_user_id = models.CharField(max_length=64, blank=True, default="")
    participant_user_ids = models.JSONField(default=list, blank=True)
    participants = models.JSONField(default=list, blank=True)
    purpose = models.CharField(max_length=128, blank=True, default="")
    start_time = models.CharField(max_length=32)
    end_time = models.CharField(max_length=32, blank=True, default="")
    address = models.TextField(blank=True, default="")
    province = models.CharField(max_length=64, blank=True, default="")
    city = models.CharField(max_length=64, blank=True, default="")
    summary = models.TextField(blank=True, default="")
    result = models.TextField(blank=True, default="")
    remark = models.TextField(blank=True, default="")
    contacts = models.JSONField(default=list, blank=True)
    photos = models.JSONField(default=list, blank=True)
    location = models.JSONField(default=dict, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_visits"
        ordering = ["-start_time", "-created_at"]
        indexes = [
            models.Index(fields=["visitor_user_id"], name="idx_crm_visit_visitor_uid"),
            models.Index(fields=["deleted_at", "start_time"], name="idx_crm_visit_del_start"),
            models.Index(fields=["deleted_at", "visitor_user_id"], name="idx_crm_visit_del_visitor"),
            GinIndex(fields=["participant_user_ids"], name="idx_crm_visit_participants"),
            models.Index(fields=["customer", "deleted_at"], name="idx_crm_visit_customer_del"),
        ]


class CrmOpportunity(RegionReferencedModel):
    REGION_NAME_FIELDS = ("dealer_customer_province", "dealer_customer_city", "district")
    opportunity_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="customer_id",
        related_name="opportunities",
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    signing_customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="signing_customer_id",
        related_name="signing_opportunities",
    )
    signing_customer_name = models.CharField(max_length=255, blank=True, default="")
    dealer_customer_id = models.CharField(max_length=64, blank=True, default="")
    dealer_customer_name = models.CharField(max_length=255, blank=True, default="")
    dealer_customer_province = models.CharField(max_length=64, blank=True, default="")
    dealer_customer_city = models.CharField(max_length=64, blank=True, default="")
    stage = models.CharField(max_length=64, blank=True, default="在跟线索")
    status = models.CharField(max_length=32, blank=True, default="进行中", db_index=True)
    owner = models.CharField(max_length=128, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    solution_owner_name = models.CharField(max_length=128, blank=True, default="")
    solution_owner_user_id = models.CharField(max_length=64, blank=True, default="")
    participants = models.JSONField(default=list, blank=True)
    participant_user_ids = models.JSONField(default=list, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    probability = models.PositiveSmallIntegerField(default=0)
    lead_source = models.CharField(max_length=32, blank=True, default="")
    lecai_announcement_id = models.CharField(max_length=128, blank=True, default="")
    source = models.CharField(max_length=128, blank=True, default="")
    competitor = models.CharField(max_length=255, blank=True, default="")
    expected_close_date = models.CharField(max_length=32, blank=True, default="")
    contract_no = models.CharField(max_length=128, blank=True, default="")
    order_time = models.CharField(max_length=32, blank=True, default="")
    contract_signing_date = models.CharField(max_length=32, blank=True, default="")
    contract_type = models.CharField(max_length=32, blank=True, default="")
    signing_company = models.CharField(max_length=32, blank=True, default="")
    auxiliary_expenses = models.JSONField(default=list, blank=True)
    contract_details = models.JSONField(default=dict, blank=True)
    last_follow_time = models.CharField(max_length=32, blank=True, default="")
    starred = models.BooleanField(default=False)
    our_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    special_price_quote = models.JSONField(default=dict, blank=True)
    project_time = models.CharField(max_length=16, blank=True, default="")
    expected_completion_start_date = models.CharField(max_length=16, blank=True, default="")
    expected_completion_end_date = models.CharField(max_length=16, blank=True, default="")
    deadline_must_finish = models.BooleanField(default=False)
    stage_desc = models.TextField(blank=True, default="")
    overview = models.TextField(blank=True, default="")
    purchase_need = models.TextField(blank=True, default="")
    classroom_count = models.CharField(max_length=64, blank=True, default="")
    can_participate = models.TextField(blank=True, default="")
    cannot_participate = models.TextField(blank=True, default="")
    key_person = models.CharField(max_length=255, blank=True, default="")
    bid_time = models.CharField(max_length=64, blank=True, default="")
    bid_remark = models.TextField(blank=True, default="")
    win_record = models.TextField(blank=True, default="")
    contract_attachment = models.TextField(blank=True, default="")
    contract_info = models.TextField(blank=True, default="")
    failure_reason = models.TextField(blank=True, default="")
    project_situation = models.CharField(max_length=32, blank=True, default="")
    bid_control_level = models.CharField(max_length=32, blank=True, default="")
    bid_score_level = models.CharField(max_length=16, blank=True, default="")
    bid_strategy = models.TextField(blank=True, default="")
    order_type = models.CharField(max_length=64, blank=True, default="产品销售")
    integration_work_types = models.JSONField(default=list, blank=True)
    integration_engineering_area = models.CharField(max_length=64, blank=True, default="")
    integration_wiring_classrooms = models.CharField(max_length=64, blank=True, default="")
    integration_equipment_classrooms = models.CharField(max_length=64, blank=True, default="")
    integration_furniture_classrooms = models.CharField(max_length=64, blank=True, default="")
    cable_included = models.CharField(max_length=16, blank=True, default="")
    cable_participatable = models.CharField(max_length=16, blank=True, default="")
    cable_not_participate_reason = models.TextField(blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunities"
        ordering = ["-updated_at", "opportunity_id"]
        indexes = [
            models.Index(fields=["deleted_at"], name="idx_crm_opp_deleted"),
            models.Index(fields=["owner_user_id"], name="idx_crm_opp_owner_uid"),
            models.Index(fields=["solution_owner_user_id"], name="idx_crm_opp_solution_uid"),
            models.Index(fields=["deleted_at", "updated_at"], name="idx_crm_opp_del_updated"),
            models.Index(fields=["deleted_at", "owner_user_id"], name="idx_crm_opp_del_owner"),
            models.Index(fields=["customer", "deleted_at"], name="idx_crm_opp_customer_del"),
            models.Index(fields=["lead_source", "deleted_at"], name="idx_crm_opp_lead_source"),
            models.Index(fields=["lecai_announcement_id"], name="idx_crm_opp_lecai_id"),
        ]


class CrmOpportunityBoardDraft(models.Model):
    id = models.CharField(primary_key=True, max_length=64)
    stage = models.CharField(max_length=32)
    fields = models.JSONField(default=dict, blank=True)
    customer = models.ForeignKey(CrmCustomer, null=True, blank=True, on_delete=models.SET_NULL)
    project_year = models.CharField(max_length=4, blank=True)
    created_by = models.CharField(max_length=64, db_index=True)
    revision = models.PositiveIntegerField(default=1)
    source_opportunity = models.ForeignKey(CrmOpportunity, null=True, blank=True, on_delete=models.SET_NULL)
    source_updated_at = models.DateTimeField(null=True, blank=True)
    duplicate_deadline_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    promoted_to = models.ForeignKey(
        CrmOpportunity, null=True, blank=True, on_delete=models.SET_NULL, related_name="promoted_board_drafts",
    )
    promoted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunity_board_drafts"
        indexes = [models.Index(fields=["project_year", "customer"], name="idx_crm_opp_draft_customer")]
        constraints = [models.UniqueConstraint(
            fields=["source_opportunity", "created_by"],
            condition=models.Q(source_opportunity__isnull=False, deleted_at__isnull=True, promoted_at__isnull=True),
            name="uq_crm_opp_active_edit_draft",
        )]


class CrmOpportunityDuplicateReview(models.Model):
    id = models.CharField(primary_key=True, max_length=64)
    draft = models.ForeignKey(CrmOpportunityBoardDraft, on_delete=models.PROTECT, related_name="duplicate_reviews")
    owner_user_id = models.CharField(max_length=64)
    approver_user_ids = models.JSONField(default=list, blank=True)
    signature = models.CharField(max_length=64)
    snapshot = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default="pending", db_index=True)
    revision = models.PositiveIntegerField(default=1)
    deadline_at = models.DateTimeField()
    reviewer_user_id = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_opportunity_duplicate_reviews"
        ordering = ["-created_at", "-id"]


class CrmContract(RegionReferencedModel):
    REGION_NAME_FIELDS = ("customer_province", "customer_city", "district")
    """A contract may be linked to an opportunity or created independently."""

    contract_id = models.CharField(max_length=64, primary_key=True)
    opportunity = models.ForeignKey(
        CrmOpportunity,
        on_delete=models.SET_NULL,
        db_column="opportunity_id",
        related_name="contracts",
        null=True,
        blank=True,
    )
    contract_source = models.CharField(max_length=16, blank=True, default="绑定商机", db_index=True)
    project_name = models.CharField(max_length=255, blank=True, default="")
    customer_id = models.CharField(max_length=64, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    customer_business_info = models.JSONField(default=dict, blank=True)
    customer_province = models.CharField(max_length=64, blank=True, default="")
    customer_city = models.CharField(max_length=64, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    owner = models.CharField(max_length=255, blank=True, default="")
    business_user_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    business_user_name = models.CharField(max_length=255, blank=True, default="")
    assigned_people_initialized = models.BooleanField(default=False)
    contract_no = models.CharField(max_length=128, blank=True, default="", db_index=True)
    contract_type = models.CharField(max_length=32, blank=True, default="")
    contract_stage = models.CharField(max_length=32, blank=True, default="", db_index=True)
    workflow_stage = models.CharField(max_length=16, blank=True, default="合同", db_index=True)
    contract_locked_at = models.DateTimeField(null=True, blank=True)
    contract_locked_by = models.CharField(max_length=64, blank=True, default="")
    contract_locked_by_name = models.CharField(max_length=255, blank=True, default="")
    split_product_lines = models.JSONField(default=list, blank=True)
    signing_company = models.CharField(max_length=128, blank=True, default="")
    signing_date = models.CharField(max_length=32, blank=True, default="")
    buyer_name = models.CharField(max_length=255, blank=True, default="")
    seller_name = models.CharField(max_length=255, blank=True, default="")
    contract_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    project_total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(max_length=32, blank=True, default="待审核", db_index=True)
    details = models.JSONField(default=dict, blank=True)
    auxiliary_expenses = models.JSONField(default=list, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_contracts"
        ordering = ["-updated_at", "contract_id"]
        indexes = [
            models.Index(fields=["opportunity", "deleted_at"], name="idx_crm_contract_opp_del"),
            models.Index(fields=["status", "deleted_at"], name="idx_crm_contract_status_del"),
        ]


class CrmWorkbenchContractWorkflow(models.Model):
    contract = models.OneToOneField(CrmContract, on_delete=models.CASCADE, related_name="workbench_workflow", primary_key=True)
    board_draft = models.OneToOneField(
        CrmOpportunityBoardDraft, null=True, blank=True, on_delete=models.PROTECT, related_name="contract_workflow",
    )
    state = models.CharField(max_length=16, default="draft", db_index=True)
    preorder_state = models.CharField(max_length=16, default="none")
    revision = models.PositiveIntegerField(default=0)
    history = models.JSONField(default=list)
    submitted_contract_revision = models.DateTimeField(null=True)
    submitted_source_revision = models.DateTimeField(null=True)

    class Meta:
        db_table = "crm_workbench_contract_workflows"


class CrmSpecialPriceRequest(models.Model):
    request_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    opportunity = models.ForeignKey(CrmOpportunity, on_delete=models.CASCADE, related_name="special_price_requests")
    opportunity_name = models.CharField(max_length=255)
    applicant_id = models.CharField(max_length=64, db_index=True)
    applicant_name = models.CharField(max_length=255)
    next_reviewer_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    reviewed_by = models.JSONField(default=list)
    reviewers = models.JSONField(default=list)
    decisions = models.JSONField(default=list)
    items = models.JSONField(default=list)
    mode = models.CharField(max_length=8)
    status = models.CharField(max_length=12, default="pending")
    plan_revision = models.CharField(max_length=64)
    solution_name = models.CharField(max_length=255, blank=True, default="")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)
    withdrawn_by = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "crm_special_price_requests"
        ordering = ["-created_at", "request_id"]
        constraints = [
            models.UniqueConstraint(fields=["opportunity"], condition=models.Q(status="pending"), name="crm_special_price_one_pending"),
        ]


class CrmShipmentRecord(models.Model):
    """One shipment event for a contract, retained as an auditable ledger row."""

    STATUS_ACTIVE = "有效"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = (
        (STATUS_ACTIVE, "有效"),
        (STATUS_VOID, "已作废"),
    )

    shipment_id = models.CharField(max_length=64, primary_key=True)
    contract = models.ForeignKey(
        CrmContract,
        on_delete=models.CASCADE,
        db_column="contract_id",
        related_name="shipment_records",
    )
    contract_no = models.CharField(max_length=128, blank=True, default="", db_index=True)
    project_name = models.CharField(max_length=255, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    shipment_date = models.CharField(max_length=32, db_index=True)
    logistics_company = models.CharField(max_length=128, blank=True, default="")
    tracking_no = models.CharField(max_length=128, blank=True, default="", db_index=True)
    delivery_address = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    created_by = models.CharField(max_length=64, blank=True, default="", db_index=True)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_shipment_records"
        ordering = ["-shipment_date", "-created_at", "shipment_id"]
        indexes = [
            models.Index(fields=["contract", "status"], name="idx_crm_ship_contract_status"),
            models.Index(fields=["shipment_date", "status"], name="idx_crm_ship_date_status"),
            models.Index(fields=["created_by", "status"], name="idx_crm_ship_creator_status"),
        ]


class CrmShipmentItem(models.Model):
    """A product-line quantity shipped in one shipment record."""

    item_id = models.CharField(max_length=64, primary_key=True)
    shipment = models.ForeignKey(
        CrmShipmentRecord,
        on_delete=models.CASCADE,
        db_column="shipment_id",
        related_name="items",
    )
    product_line_id = models.CharField(max_length=128)
    product_archive_id = models.BigIntegerField(null=True, blank=True)
    kingdee_code = models.CharField(max_length=128, blank=True, default="")
    product_name = models.CharField(max_length=255, blank=True, default="")
    spec_model = models.CharField(max_length=255, blank=True, default="")
    brand_model = models.CharField(max_length=255, blank=True, default="")
    unit = models.CharField(max_length=32, blank=True, default="")
    contract_quantity_snapshot = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    shipped_quantity = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_shipment_items"
        ordering = ["sort_order", "item_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["shipment", "product_line_id"],
                name="uniq_crm_ship_line",
            ),
        ]
        indexes = [
            models.Index(fields=["shipment", "sort_order"], name="idx_crm_ship_item_order"),
            models.Index(fields=["product_line_id"], name="idx_crm_ship_item_line"),
        ]


class CrmInvoiceApplication(models.Model):
    """A customer-level invoice request that may allocate amounts to many contracts."""

    STATUS_APPLICATION = "申请开票"
    STATUS_ISSUED = "已开票"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = (
        (STATUS_APPLICATION, "申请开票"),
        (STATUS_ISSUED, "已开票"),
        (STATUS_VOID, "已作废"),
    )

    application_id = models.CharField(max_length=64, primary_key=True)
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="customer_id",
        related_name="invoice_applications",
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    customer_business_info = models.JSONField(default=dict, blank=True)
    company_entity_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    company_business_info = models.JSONField(default=dict, blank=True)
    contract_items = models.JSONField(default=list, blank=True)
    non_contract_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    invoice_type = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_APPLICATION, db_index=True)
    invoice_number = models.CharField(max_length=128, blank=True, default="", db_index=True)
    invoice_date = models.CharField(max_length=32, blank=True, default="")
    attachment = models.JSONField(default=dict, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_invoice_applications"
        ordering = ["-updated_at", "application_id"]
        indexes = [
            models.Index(fields=["customer", "status"], name="idx_crm_inv_cust_status"),
            models.Index(fields=["invoice_number", "status"], name="idx_crm_inv_no_status"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice_number"],
                condition=(
                    models.Q(invoice_number__gt="")
                    & ~models.Q(status="已作废")
                ),
                name="uniq_crm_invoice_number_active",
            ),
        ]


class CrmPaymentRecord(models.Model):
    """A customer-level receipt record that may allocate amounts to many contracts."""

    STATUS_REGISTERED = "收款登记"
    STATUS_RECEIVED = "已收款"
    STATUS_VOID = "已作废"
    STATUS_CHOICES = (
        (STATUS_RECEIVED, "已收款"),
        (STATUS_VOID, "已作废"),
    )

    record_id = models.CharField(max_length=64, primary_key=True)
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="customer_id",
        related_name="payment_records",
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    customer_business_info = models.JSONField(default=dict, blank=True)
    company_entity_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    company_business_info = models.JSONField(default=dict, blank=True)
    contract_items = models.JSONField(default=list, blank=True)
    non_contract_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=64, blank=True, default="")
    note = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_RECEIVED, db_index=True)
    payment_number = models.CharField(max_length=128, blank=True, default="", db_index=True)
    payment_date = models.CharField(max_length=32, blank=True, default="")
    attachment = models.JSONField(default=dict, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_payment_records"
        ordering = ["-updated_at", "record_id"]
        indexes = [
            models.Index(fields=["customer", "status"], name="idx_crm_pay_cust_status"),
            models.Index(fields=["payment_number", "status"], name="idx_crm_pay_no_status"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["payment_number"],
                condition=(
                    models.Q(payment_number__gt="")
                    & ~models.Q(status="已作废")
                ),
                name="uniq_crm_payment_number_active",
            ),
        ]


class CrmExpenseRecord(models.Model):
    """An expense that can be progressively allocated to CRM contracts."""

    BORROWING_WRITEOFF_PREFIX = "borrow-writeoff-"
    STATUS_PENDING = "待分摊"
    STATUS_ALLOCATING = "分摊中"
    STATUS_ARCHIVED = "已归集"
    STATUS_CHOICES = (
        (STATUS_PENDING, "待分摊"),
        (STATUS_ALLOCATING, "分摊中"),
        (STATUS_ARCHIVED, "已归集"),
    )

    expense_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=255)
    expense_type = models.CharField(max_length=64, blank=True, default="其他")
    expense_date = models.CharField(max_length=32, blank=True, default="")
    company_entity_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    company_name = models.CharField(max_length=255, blank=True, default="")
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    created_by = models.CharField(max_length=64, blank=True, default="", db_index=True)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_expense_records"
        ordering = ["-expense_date", "-updated_at", "expense_id"]
        indexes = [
            models.Index(fields=["status", "deleted_at"], name="idx_crm_exp_status_del"),
            models.Index(fields=["expense_date", "deleted_at"], name="idx_crm_exp_date_del"),
            models.Index(fields=["created_by", "deleted_at"], name="idx_crm_exp_creator_del"),
        ]


class CrmExpenseAllocation(models.Model):
    LEVEL_SALESPERSON = "salesperson"
    LEVEL_CUSTOMER = "customer"
    LEVEL_CONTRACT = "contract"
    LEVEL_CHOICES = (
        (LEVEL_SALESPERSON, "业务员"),
        (LEVEL_CUSTOMER, "客户"),
        (LEVEL_CONTRACT, "合同"),
    )

    allocation_id = models.CharField(max_length=64, primary_key=True)
    expense = models.ForeignKey(
        CrmExpenseRecord,
        on_delete=models.CASCADE,
        db_column="expense_id",
        related_name="allocations",
    )
    target_level = models.CharField(max_length=16, choices=LEVEL_CHOICES)
    salesperson_user_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    salesperson_name = models.CharField(max_length=255, blank=True, default="")
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="customer_id",
        related_name="expense_allocations",
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    contract = models.ForeignKey(
        CrmContract,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="contract_id",
        related_name="expense_allocations",
    )
    contract_no = models.CharField(max_length=128, blank=True, default="")
    project_name = models.CharField(max_length=255, blank=True, default="")
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_expense_allocations"
        ordering = ["sort_order", "allocation_id"]
        indexes = [
            models.Index(fields=["expense", "sort_order"], name="idx_crm_exp_alloc_order"),
            models.Index(fields=["customer"], name="idx_crm_exp_alloc_cust"),
            models.Index(fields=["contract"], name="idx_crm_exp_alloc_contract"),
        ]


class CrmOpportunityDailySnapshot(models.Model):
    snapshot_date = models.DateField(db_index=True)
    captured_at = models.DateTimeField(default=timezone.now)
    opportunity_id = models.CharField(max_length=64)
    opportunity_name = models.CharField(max_length=255, blank=True, default="")
    customer_id = models.CharField(max_length=64, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    stage = models.CharField(max_length=64, blank=True, default="")
    status = models.CharField(max_length=32, blank=True, default="")
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=128, blank=True, default="")
    department_id = models.CharField(max_length=64, blank=True, default="")
    department_name = models.CharField(max_length=255, blank=True, default="")
    business_user_id = models.CharField(max_length=64, blank=True, default="")
    business_user_name = models.CharField(max_length=255, blank=True, default="")
    order_type = models.CharField(max_length=64, blank=True, default="")
    project_situation = models.CharField(max_length=32, blank=True, default="")
    integration_work_types = models.JSONField(default=list, blank=True)
    lead_source = models.CharField(max_length=32, blank=True, default="")
    project_time = models.CharField(max_length=16, blank=True, default="")
    expected_close_date = models.CharField(max_length=32, blank=True, default="")
    our_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunity_daily_snapshots"
        ordering = ["-snapshot_date", "stage", "opportunity_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["snapshot_date", "opportunity_id"],
                name="uniq_crm_opp_snapshot_day",
            ),
        ]
        indexes = [
            models.Index(fields=["snapshot_date", "stage", "status"], name="idx_crm_opp_snap_stage"),
            models.Index(fields=["snapshot_date", "owner_user_id"], name="idx_crm_opp_snap_owner"),
            models.Index(fields=["snapshot_date", "department_id"], name="idx_crm_opp_snap_dept"),
            models.Index(fields=["snapshot_date", "business_user_id"], name="idx_crm_opp_snap_biz"),
            models.Index(fields=["snapshot_date", "order_type"], name="idx_crm_opp_snap_order"),
        ]


class CrmOpportunityStar(models.Model):
    opportunity = models.ForeignKey(
        CrmOpportunity,
        on_delete=models.CASCADE,
        db_column="opportunity_id",
        related_name="stars",
    )
    user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunity_stars"
        ordering = ["user_id", "-updated_at", "opportunity_id"]
        constraints = [
            models.UniqueConstraint(fields=["opportunity", "user_id"], name="uniq_crm_opportunity_star_user"),
        ]
        indexes = [
            models.Index(fields=["user_id", "opportunity"], name="idx_crm_opp_star_user"),
        ]


class CrmOpportunityIntegrator(models.Model):
    integrator_id = models.CharField(max_length=64, primary_key=True)
    opportunity = models.ForeignKey(
        CrmOpportunity,
        on_delete=models.CASCADE,
        db_column="opportunity_id",
        related_name="integrators",
    )
    name = models.CharField(max_length=255, blank=True, default="")
    ability = models.CharField(max_length=64, blank=True, default="")
    accept = models.CharField(max_length=16, blank=True, default="")
    vote = models.CharField(max_length=16, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunity_integrators"
        ordering = ["sort_order", "integrator_id"]


class CrmOpportunityCompetitor(models.Model):
    competitor_id = models.CharField(max_length=64, primary_key=True)
    opportunity = models.ForeignKey(
        CrmOpportunity,
        on_delete=models.CASCADE,
        db_column="opportunity_id",
        related_name="competitors",
    )
    vendor = models.CharField(max_length=255, blank=True, default="")
    detail = models.TextField(blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_opportunity_competitors"
        ordering = ["sort_order", "competitor_id"]


class CrmProcurementAnnouncement(RegionReferencedModel):
    REGION_NAME_FIELDS = ("province_name", "city_name", "district")
    region_resolution = models.JSONField(default=dict, blank=True)
    POOL_PRE_ANNOUNCEMENT = "采购预公告池"
    POOL_RESULT = "采购结果池"
    PROCESS_PENDING = "招采情报池"
    PROCESS_CONVERTED = "已转化商机"
    PROCESS_INVALID = "无关联信息"
    PROCESS_STATUS_CHOICES = [
        (PROCESS_PENDING, PROCESS_PENDING),
        (PROCESS_CONVERTED, PROCESS_CONVERTED),
        (PROCESS_INVALID, PROCESS_INVALID),
    ]

    # The pool predates multi-source ingestion and keeps announcement_id as
    # its public primary key for compatibility with CRM opportunities and
    # existing URLs.  Source-aware de-duplication is handled by the archive
    # model below; this field is retained for display and legacy imports.
    announcement_id = models.CharField(max_length=128, primary_key=True)
    source = models.CharField(max_length=64, blank=True, default="procurement-intelligence")
    subscription_name = models.CharField(max_length=128, blank=True, default="")
    title = models.TextField(blank=True, default="")
    project_code = models.CharField(max_length=128, blank=True, default="")
    project_name = models.TextField(blank=True, default="")
    purchaser_org_name = models.TextField(blank=True, default="")
    bid_supplier_org_name = models.TextField(blank=True, default="")
    purchase_way_name = models.CharField(max_length=128, blank=True, default="")
    first_ann_type_name = models.CharField(max_length=64, blank=True, default="")
    second_ann_type_name = models.CharField(max_length=64, blank=True, default="")
    province_name = models.CharField(max_length=128, blank=True, default="")
    city_name = models.CharField(max_length=128, blank=True, default="")
    announcement_url = models.TextField(blank=True, default="")
    released_time = models.DateTimeField(null=True, blank=True)
    apply_expire_time = models.DateTimeField(null=True, blank=True)
    tender_expire_time = models.DateTimeField(null=True, blank=True)
    budget_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    bid_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    content = models.TextField(blank=True, default="")
    content_hash = models.CharField(max_length=64, blank=True, default="")
    pool_stage = models.CharField(max_length=64, blank=True, default="")
    process_status = models.CharField(max_length=32, choices=PROCESS_STATUS_CHOICES, default=PROCESS_PENDING)
    related_user_ids = models.JSONField(default=list, blank=True)
    related_user_names = models.JSONField(default=list, blank=True)
    pending_user_ids = models.JSONField(default=list, blank=True)
    pending_user_names = models.JSONField(default=list, blank=True)
    ignore_reasons = models.JSONField(default=list, blank=True)
    imported_at = models.DateTimeField(auto_now=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_procurement_announcements"
        ordering = ["-released_time", "announcement_id"]
        indexes = [
            models.Index(fields=["source", "announcement_id"], name="idx_crm_proc_source_id"),
            models.Index(fields=["pool_stage", "released_time"], name="idx_crm_proc_pool_time"),
            models.Index(fields=["process_status", "released_time"], name="idx_crm_proc_status_time"),
            models.Index(fields=["first_ann_type_name"], name="idx_crm_proc_first_type"),
            models.Index(fields=["second_ann_type_name"], name="idx_crm_proc_second_type"),
        ]


class CrmProcurementAnnouncementArchive(RegionReferencedModel):
    REGION_NAME_FIELDS = ("province_name", "city_name", "district")
    region_resolution = models.JSONField(default=dict, blank=True)
    """Source-of-truth copy of non-empty announcements received by CRM.

    This table is deliberately separate from ``CrmProcurementAnnouncement``:
    the latter is the user-facing, rule-matched pool and therefore cannot be
    used as an ingestion ledger.  A source and its upstream ID form the
    stable identity, while the payload/content hashes let the synchronizer
    recognize a genuinely new or changed announcement.
    """

    source = models.CharField(max_length=64, default="procurement-intelligence")
    announcement_id = models.CharField(max_length=128)
    subscription_name = models.CharField(max_length=128, blank=True, default="")
    title = models.TextField(blank=True, default="")
    project_code = models.CharField(max_length=128, blank=True, default="")
    project_name = models.TextField(blank=True, default="")
    purchaser_org_name = models.TextField(blank=True, default="")
    bid_supplier_org_name = models.TextField(blank=True, default="")
    purchase_way_name = models.CharField(max_length=128, blank=True, default="")
    first_ann_type_name = models.CharField(max_length=64, blank=True, default="")
    second_ann_type_name = models.CharField(max_length=64, blank=True, default="")
    province_name = models.CharField(max_length=128, blank=True, default="")
    city_name = models.CharField(max_length=128, blank=True, default="")
    announcement_url = models.TextField(blank=True, default="")
    released_time = models.DateTimeField(null=True, blank=True)
    apply_expire_time = models.DateTimeField(null=True, blank=True)
    tender_expire_time = models.DateTimeField(null=True, blank=True)
    budget_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    bid_amount = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    content = models.TextField(blank=True, default="")
    content_is_full = models.BooleanField(default=False)
    # Keep the source response for future re-filtering without another fetch.
    source_payload = models.JSONField(default=dict, blank=True)
    content_hash = models.CharField(max_length=64, blank=True, default="")
    payload_hash = models.CharField(max_length=64, blank=True, default="")
    last_source_date = models.DateField(null=True, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_procurement_announcement_archive"
        ordering = ["-released_time", "source", "announcement_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "announcement_id"],
                name="uniq_crm_proc_archive_source_id",
            ),
        ]
        indexes = [
            models.Index(fields=["source", "last_seen_at"], name="idx_crm_proc_arc_source_seen"),
            models.Index(fields=["content_hash"], name="idx_crm_proc_arc_content_hash"),
            models.Index(fields=["last_source_date"], name="idx_crm_proc_arc_source_date"),
            models.Index(fields=["province_name", "released_time"], name="idx_crm_proc_arc_prov_rel"),
        ]


class CrmProcurementAnnouncementRuleEvaluation(models.Model):
    """Immutable-in-meaning per-person filtering checkpoint.

    There is intentionally no global ``announcement + decision`` gate.  A
    person can be unmatched while another person receives the same item, and
    a later rule edit must not silently replay old announcements.  The
    unique tuple below records one evaluation for each person/content/rule
    version; historical rule revision and matched fields remain inspectable.
    """

    archive = models.ForeignKey(
        CrmProcurementAnnouncementArchive,
        on_delete=models.CASCADE,
        db_column="archive_id",
        related_name="rule_evaluations",
    )
    user_id = models.CharField(max_length=64)
    decision = models.CharField(max_length=32)
    rule_mode = models.CharField(max_length=16, default="custom")
    rule_revision = models.PositiveBigIntegerField(default=1)
    matched_fields = models.JSONField(default=list, blank=True)
    content_hash = models.CharField(max_length=64, blank=True, default="")
    match_hash = models.CharField(max_length=64, blank=True, default="")
    evaluated_at = models.DateTimeField(auto_now=True)
    first_evaluated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_procurement_announcement_rule_evaluations"
        ordering = ["archive_id", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["archive", "user_id", "content_hash", "match_hash", "rule_revision"],
                name="uniq_crm_proc_eval_version",
            ),
        ]
        indexes = [
            models.Index(fields=["user_id", "decision"], name="idx_crm_proc_eval_user_dec"),
            models.Index(fields=["archive", "content_hash"], name="idx_crm_proc_eval_arc_hash"),
            models.Index(fields=["archive", "match_hash"], name="idx_crm_proc_eval_match"),
        ]


class CrmProcurementRuleSetting(models.Model):
    setting_key = models.CharField(max_length=64, unique=True, default="default")
    keywords = models.JSONField(default=dict, blank=True)
    enabled = models.JSONField(default=dict, blank=True)
    api_key_ciphertext = models.TextField(blank=True, default="")
    api_key_tail = models.CharField(max_length=8, blank=True, default="")
    revision = models.PositiveBigIntegerField(default=1)
    sync_status = models.CharField(max_length=32, blank=True, default="never")
    last_sync_started_at = models.DateTimeField(null=True, blank=True)
    last_sync_finished_at = models.DateTimeField(null=True, blank=True)
    last_sync_success_at = models.DateTimeField(null=True, blank=True)
    last_sync_stats = models.JSONField(default=dict, blank=True)
    last_sync_error = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_procurement_rule_settings"
        ordering = ["setting_key"]


class CrmProcurementUserRule(models.Model):
    MODE_CUSTOM = "custom"

    user = models.OneToOneField(
        Employee,
        on_delete=models.CASCADE,
        db_column="user_id",
        primary_key=True,
        related_name="+",
    )
    mode = models.CharField(max_length=16, default=MODE_CUSTOM)
    keywords = models.JSONField(default=dict, blank=True)
    enabled = models.JSONField(default=dict, blank=True)
    preferred_provinces = models.JSONField(default=list, blank=True)
    preferred_province_codes = models.JSONField(default=list, blank=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_by = models.ForeignKey(
        Employee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        from .crm.region_directory import local_snapshot, province_names, RegionDirectoryError
        snapshot = local_snapshot()
        fields = kwargs.get("update_fields")
        if fields is None or {"preferred_provinces", "preferred_province_codes"}.intersection(fields):
            values = self.preferred_provinces
            if fields is not None and "preferred_provinces" not in fields:
                values = self.preferred_province_codes
            if values and snapshot is None:
                raise RegionDirectoryError("后台区域快照尚未就绪，请刷新区域目录")
            self.preferred_provinces = province_names(values, strict=True, snapshot=snapshot) if values else []
            self.preferred_province_codes = [row["code"] for value in self.preferred_provinces
                if (row := snapshot.resolve(value, "province"))]
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"preferred_provinces", "preferred_province_codes"}
        return super().save(*args, **kwargs)

    class Meta:
        db_table = "crm_procurement_user_rules"
        ordering = ["user_id"]


class CrmProcurementAnnouncementRecipient(models.Model):
    STATUS_PENDING = "pending"
    STATUS_IGNORED = "ignored"
    STATUS_CONVERTED = "converted"
    STATUS_CHOICES = [
        (STATUS_PENDING, "待处理"),
        (STATUS_IGNORED, "已忽略"),
        (STATUS_CONVERTED, "已转化"),
    ]
    RULE_TEMPLATE = "template"
    RULE_CUSTOM = "custom"
    RULE_LEGACY = "legacy"

    announcement = models.ForeignKey(
        CrmProcurementAnnouncement,
        on_delete=models.CASCADE,
        db_column="announcement_id",
        related_name="recipients",
    )
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    rule_mode = models.CharField(max_length=16, default=RULE_TEMPLATE)
    rule_revision = models.PositiveBigIntegerField(default=1)
    matched_fields = models.JSONField(default=list, blank=True)
    # Hash of the source payload that produced this match.  It lets the
    # synchronizer retain the person's original decision when a later source
    # refresh changes the announcement.
    content_hash = models.CharField(max_length=64, blank=True, default="")
    ignore_reason = models.TextField(blank=True, default="")
    ignored_at = models.DateTimeField(null=True, blank=True)
    converted_opportunity_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_procurement_announcement_recipients"
        ordering = ["announcement_id", "user_name", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["announcement", "user_id"],
                name="uniq_crm_proc_recipient_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user_id", "status"], name="idx_crm_proc_rec_user_status"),
            models.Index(fields=["status", "updated_at"], name="idx_crm_proc_rec_status_time"),
        ]


class CrmProcurementProcessedAnnouncement(models.Model):
    source = models.CharField(max_length=64, default="procurement-intelligence")
    announcement_id = models.CharField(max_length=128)
    released_date = models.DateField(null=True, blank=True)
    decision = models.CharField(max_length=32)
    rule_revision = models.PositiveBigIntegerField(default=1)
    content_hash = models.CharField(max_length=64, blank=True, default="")
    payload_hash = models.CharField(max_length=64, blank=True, default="")
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_evaluated_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_procurement_processed_announcements"
        ordering = ["-processed_at", "source", "announcement_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "announcement_id"],
                name="uniq_crm_proc_processed_source_id",
            ),
        ]
        indexes = [
            models.Index(fields=["released_date", "processed_at"], name="idx_crm_proc_done_date"),
            models.Index(fields=["decision", "processed_at"], name="idx_crm_proc_done_decision"),
        ]


class DingTalkAttendanceRecord(models.Model):
    CHECK_TYPE_ON_DUTY = "OnDuty"
    CHECK_TYPE_OFF_DUTY = "OffDuty"
    CHECK_TYPE_CHOICES = [
        (CHECK_TYPE_ON_DUTY, "上班卡"),
        (CHECK_TYPE_OFF_DUTY, "下班卡"),
    ]

    ATTENDANCE_TYPE_OFFICE = "office"
    ATTENDANCE_TYPE_OUTSIDE = "outside"
    ATTENDANCE_TYPE_CHOICES = [
        (ATTENDANCE_TYPE_OFFICE, "办公室"),
        (ATTENDANCE_TYPE_OUTSIDE, "外勤"),
    ]

    record_id = models.BigIntegerField(primary_key=True)
    user = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="user_id",
        related_name="attendance_records",
    )
    record_date = models.DateField()
    planned_check_time = models.DateTimeField(null=True, blank=True)
    actual_check_time = models.DateTimeField(null=True, blank=True)
    check_type = models.CharField(max_length=16, choices=CHECK_TYPE_CHOICES)
    label = models.CharField(max_length=32, blank=True, default="")
    attendance_type = models.CharField(max_length=16, choices=ATTENDANCE_TYPE_CHOICES, default=ATTENDANCE_TYPE_OFFICE)
    outside_photo_url = models.TextField(blank=True, default="")
    outside_remark = models.TextField(blank=True, default="")
    outside_address = models.TextField(blank=True, default="")
    outside_longitude = models.DecimalField(max_digits=11, decimal_places=6, null=True, blank=True)
    outside_latitude = models.DecimalField(max_digits=11, decimal_places=6, null=True, blank=True)
    plan_id = models.BigIntegerField(null=True, blank=True)
    class_id = models.BigIntegerField(null=True, blank=True)
    group_id = models.BigIntegerField(null=True, blank=True)
    source_type = models.CharField(max_length=32, blank=True, default="")
    location_method = models.CharField(max_length=32, blank=True, default="")
    approve_id = models.CharField(max_length=128, blank=True, default="")
    approve_tag_name = models.CharField(max_length=128, blank=True, default="")
    proc_inst_id = models.CharField(max_length=128, blank=True, default="")
    is_legal = models.CharField(max_length=8, blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "dingtalk_attendance_records"
        ordering = ["-record_date", "-actual_check_time", "-record_id"]
        indexes = [
            models.Index(fields=["record_date", "user"], name="idx_attn_date_user"),
            models.Index(fields=["user", "record_date"], name="idx_attn_user_date"),
            models.Index(fields=["attendance_type", "record_date"], name="idx_attn_type_date"),
            models.Index(fields=["label", "record_date"], name="idx_attn_label_date"),
        ]


class DingTalkLeaveRecord(models.Model):
    user = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="user_id",
        related_name="leave_records",
    )
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    leave_code = models.CharField(max_length=128, blank=True, default="")
    duration_percent = models.IntegerField(default=0)
    duration_unit = models.CharField(max_length=32, blank=True, default="")
    raw_payload = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "dingtalk_leave_records"
        ordering = ["-start_time", "-id"]
        indexes = [
            models.Index(fields=["user", "start_time"], name="idx_leave_user_start"),
            models.Index(fields=["start_time", "end_time"], name="idx_leave_time_range"),
            models.Index(fields=["leave_code"], name="idx_leave_code"),
        ]


class CrmAttendanceGroupSetting(models.Model):
    attendance_group = models.ForeignKey(
        "CrmAttendanceGroupTemplate",
        on_delete=models.PROTECT,
        db_column="attendance_group_id",
        related_name="attendance_settings",
        null=True,
        blank=True,
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        db_column="department_id",
        related_name="crm_attendance_settings",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_attendance_settings",
    )
    department_name = models.CharField(max_length=255, blank=True, default="")
    employee_name = models.CharField(max_length=255, blank=True, default="")
    attendance_enabled = models.BooleanField(default=True)
    attendance_time = models.CharField(max_length=255, blank=True, default="")
    non_attendance_time = models.CharField(max_length=255, blank=True, default="")
    required_visit_count = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_group_settings"
        ordering = ["department_id", "employee_name", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["department", "employee"], name="uniq_crm_attn_group_emp"),
        ]
        indexes = [
            models.Index(fields=["department", "employee"], name="idx_crm_attn_group_emp"),
            models.Index(fields=["employee", "attendance_enabled"], name="idx_crm_attn_emp_enabled"),
        ]


class CrmAttendanceGroupMonthSetting(models.Model):
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        db_column="department_id",
        related_name="crm_attendance_month_settings",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_attendance_month_settings",
    )
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField()
    department_name = models.CharField(max_length=255, blank=True, default="")
    employee_name = models.CharField(max_length=255, blank=True, default="")
    attendance_enabled = models.BooleanField(default=True)
    attendance_time = models.CharField(max_length=255, blank=True, default="")
    non_attendance_time = models.CharField(max_length=255, blank=True, default="")
    required_visit_count = models.PositiveIntegerField(default=0)
    rule_source = models.CharField(max_length=16, default="legacy")
    group_name = models.CharField(max_length=64, blank=True, default="")
    group_id_snapshot = models.CharField(max_length=64, blank=True, default="")
    roster_generation = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_group_month_settings"
        ordering = ["year", "month", "department_id", "employee_name", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["year", "month", "department", "employee"], name="uniq_crm_attn_group_month_emp"),
        ]
        indexes = [
            models.Index(fields=["year", "month"], name="idx_crm_attn_month_ym"),
            models.Index(fields=["employee", "year", "month"], name="idx_crm_attn_month_emp"),
        ]


class CrmAttendanceRosterMember(models.Model):
    """Attendance membership, independent of hiring date and department changes."""

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, primary_key=True)
    active = models.BooleanField(default=True)
    generation = models.PositiveIntegerField(default=0)
    entered_month = models.DateField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_roster_members"


class CrmAttendanceConfigurationVersion(models.Model):
    """Effective-month snapshots for group rules and personnel assignments."""

    kind = models.CharField(max_length=16)
    subject_key = models.CharField(max_length=128)
    effective_month = models.DateField()
    configuration = models.JSONField(default=dict)
    changed_by = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_configuration_versions"
        constraints = [models.UniqueConstraint(fields=["kind", "subject_key", "effective_month"], name="uniq_crm_attn_config_month")]
        indexes = [models.Index(fields=["kind", "subject_key", "effective_month"], name="idx_crm_attn_config_month")]


class CrmAttendanceGroupTemplate(models.Model):
    SYSTEM_NO_ATTENDANCE_KEY = "system-no-attendance"
    SYSTEM_NOT_ATTENDING_KEY = "system-not-attending"

    template_key = models.CharField(max_length=64, unique=True, default="default")
    name = models.CharField(max_length=64, unique=True)
    is_default = models.BooleanField(default=False)
    attendance_time = models.CharField(max_length=255, blank=True, default="")
    non_attendance_time = models.CharField(max_length=255, blank=True, default="")
    required_visit_count = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_builtin(self):
        return self.template_key in {self.SYSTEM_NO_ATTENDANCE_KEY, self.SYSTEM_NOT_ATTENDING_KEY}

    @property
    def exclude_from_visit_stats(self):
        return self.template_key == self.SYSTEM_NOT_ATTENDING_KEY

    class Meta:
        db_table = "crm_attendance_group_templates"
        ordering = ["-is_default", "created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="uniq_crm_attn_default_tpl",
            ),
        ]


class CrmAttendanceAbnormalRemark(models.Model):
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_attendance_abnormal_remarks",
    )
    abnormal_date = models.DateField()
    remark = models.TextField(blank=True, default="")
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_abnormal_remarks"
        ordering = ["-abnormal_date", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "abnormal_date"], name="uniq_crm_attn_abn_emp_date"),
        ]
        indexes = [
            models.Index(fields=["employee", "abnormal_date"], name="idx_crm_attn_abn_emp_date"),
            models.Index(fields=["abnormal_date"], name="idx_crm_attn_abn_date"),
        ]


class CrmAttendanceAbnormalRecord(models.Model):
    REVIEW_STATUS_PENDING = "pending"
    REVIEW_STATUS_CONFIRMED_ABNORMAL = "confirmed_abnormal"
    REVIEW_STATUS_CONFIRMED_NORMAL = "confirmed_normal"
    REVIEW_STATUS_CHOICES = (
        (REVIEW_STATUS_PENDING, "待确认"),
        (REVIEW_STATUS_CONFIRMED_ABNORMAL, "确认异常"),
        (REVIEW_STATUS_CONFIRMED_NORMAL, "确认非异常"),
    )

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_attendance_abnormal_records",
    )
    abnormal_date = models.DateField()
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    day = models.PositiveSmallIntegerField()
    is_abnormal = models.BooleanField(default=True)
    review_status = models.CharField(max_length=32, choices=REVIEW_STATUS_CHOICES, default=REVIEW_STATUS_PENDING)
    remark = models.TextField(blank=True, default="")
    reviewed_by = models.CharField(max_length=64, blank=True, default="")
    reviewed_by_name = models.CharField(max_length=255, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_role = models.CharField(max_length=32, blank=True, default="")
    reviewer_level = models.PositiveSmallIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    calculated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_attendance_abnormal_records"
        ordering = ["-abnormal_date", "employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "year", "month", "day"], name="uniq_crm_attn_abn_emp_ymd"),
        ]
        indexes = [
            models.Index(fields=["employee", "is_abnormal", "abnormal_date"], name="idx_crm_attn_abn_rec_emp"),
            models.Index(fields=["abnormal_date", "is_abnormal"], name="idx_crm_attn_abn_rec_date"),
            models.Index(fields=["employee", "review_status", "abnormal_date"], name="idx_crm_attn_abn_review"),
        ]


class CrmAttendanceAbnormalRecordHistory(models.Model):
    CHANGE_TYPE_REMARK = "remark"
    CHANGE_TYPE_STATUS = "status"
    CHANGE_TYPE_BOTH = "both"
    CHANGE_TYPE_CHOICES = (
        (CHANGE_TYPE_REMARK, "异常说明"),
        (CHANGE_TYPE_STATUS, "确认状态"),
        (CHANGE_TYPE_BOTH, "确认状态和异常说明"),
    )

    record = models.ForeignKey(
        CrmAttendanceAbnormalRecord,
        on_delete=models.CASCADE,
        related_name="histories",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_attendance_abnormal_record_histories",
    )
    abnormal_date = models.DateField()
    change_type = models.CharField(max_length=16, choices=CHANGE_TYPE_CHOICES)
    before_status = models.CharField(max_length=32, blank=True, default="")
    after_status = models.CharField(max_length=32, blank=True, default="")
    before_remark = models.TextField(blank=True, default="")
    after_remark = models.TextField(blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=255, blank=True, default="")
    actor_role = models.CharField(max_length=32, blank=True, default="")
    actor_level = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_attendance_abnormal_record_histories"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["record", "created_at"], name="idx_crm_attn_abn_hist_rec"),
            models.Index(fields=["employee", "abnormal_date"], name="idx_crm_attn_abn_hist_emp"),
        ]


class CrmSalespersonPlannedRegion(RegionReferencedModel):
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        db_column="department_id",
        related_name="crm_salesperson_planned_regions",
    )
    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="crm_salesperson_planned_regions",
    )
    department_name = models.CharField(max_length=255, blank=True, default="")
    employee_name = models.CharField(max_length=255, blank=True, default="")
    province = models.CharField(max_length=64)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_salesperson_planned_regions"
        ordering = ["department_id", "employee_name", "employee_id", "sort_order", "province"]
        constraints = [
            models.UniqueConstraint(
                fields=["department", "employee", "province"],
                name="uniq_crm_sales_plan_region",
            ),
        ]
        indexes = [
            models.Index(fields=["department", "employee"], name="idx_crm_sales_plan_emp"),
        ]


class CrmWorkLog(models.Model):
    log_id = models.CharField(max_length=64, primary_key=True)
    employee_user_id = models.CharField(max_length=64)
    employee_name = models.CharField(max_length=255, blank=True, default="")
    work_date = models.DateField()
    city = models.CharField(max_length=255, blank=True, default="")
    companions = models.TextField(blank=True, default="")
    other_text = models.TextField(blank=True, default="")
    attendance_explanation = models.TextField(blank=True, default="")
    system_rating = models.CharField(max_length=8, blank=True, default="")
    completeness = models.PositiveSmallIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    submitted_at = models.DateTimeField(null=True, blank=True)
    review_status = models.CharField(max_length=16, blank=True, default="")
    review_revision = models.PositiveIntegerField(default=0)
    reviewed_revision = models.PositiveIntegerField(default=0)
    reviewed_by = models.CharField(max_length=64, blank=True, default="")
    reviewed_by_name = models.CharField(max_length=255, blank=True, default="")
    reviewer_level = models.PositiveSmallIntegerField(default=0)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True, default="")
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_work_logs"
        ordering = ["-work_date", "employee_name", "employee_user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee_user_id", "work_date"],
                name="uniq_crm_worklog_emp_date",
            ),
        ]
        indexes = [
            models.Index(fields=["employee_user_id", "work_date"], name="idx_crm_worklog_emp_date"),
            models.Index(fields=["work_date", "updated_at"], name="idx_crm_worklog_date_upd"),
        ]


class CrmWorkLogComment(models.Model):
    """Independent log discussion; writing a comment never changes the log revision."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    work_log = models.ForeignKey(CrmWorkLog, on_delete=models.PROTECT, related_name="comments")
    author_user_id = models.CharField(max_length=64)
    author_name = models.CharField(max_length=255, blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    content = models.TextField()
    activity_key = models.CharField(max_length=80, blank=True, default="")
    activity_label = models.CharField(max_length=255, blank=True, default="")
    audiences = models.JSONField(default=list)
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_work_log_comments"
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(
            fields=["work_log", "author_user_id", "request_id"], name="uniq_worklog_comment_request")]


class CrmWorkLogCommentRecipient(models.Model):
    """Recipients are resolved at posting time; later organization edits do not expand them."""

    comment = models.ForeignKey(CrmWorkLogComment, on_delete=models.CASCADE, related_name="recipients")
    user_id = models.CharField(max_length=64)
    name = models.CharField(max_length=255, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "crm_work_log_comment_recipients"
        constraints = [models.UniqueConstraint(
            fields=["comment", "user_id"], name="uniq_worklog_comment_recipient")]
        indexes = [models.Index(fields=["user_id", "comment"], name="idx_worklog_comment_recipient")]


class CrmVisitWeekComment(models.Model):
    """Append-only weekly discussion, independent of daily logs and visit targets."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee_user_id = models.CharField(max_length=64)
    month = models.DateField()  # First day of the selected month.
    week_start = models.DateField()  # Monday, including cross-month weeks.
    author_user_id = models.CharField(max_length=64)
    author_name = models.CharField(max_length=255, blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    content = models.TextField()
    request_id = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_visit_week_comments"
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(
            fields=["author_user_id", "request_id"], name="uniq_visit_week_comment_req")]
        indexes = [models.Index(fields=["month", "week_start", "employee_user_id", "-created_at"],
            name="idx_visit_week_comment_period")]


class CrmVisitWeekCommentRead(models.Model):
    comment = models.ForeignKey(CrmVisitWeekComment, on_delete=models.CASCADE, related_name="reads")
    user_id = models.CharField(max_length=64)
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_visit_week_comment_reads"
        constraints = [models.UniqueConstraint(
            fields=["comment", "user_id"], name="uniq_visit_week_comment_read")]


class CrmWorkLogReviewEvent(models.Model):
    """Immutable submission/review evidence, retained even if a log is removed."""

    work_log = models.ForeignKey(CrmWorkLog, null=True, on_delete=models.SET_NULL, related_name="review_events")
    employee_user_id = models.CharField(max_length=64)
    work_date = models.DateField()
    action = models.CharField(max_length=24)
    log_revision = models.PositiveIntegerField(default=0)
    actor_user_id = models.CharField(max_length=64)
    actor_name = models.CharField(max_length=255, blank=True, default="")
    actor_role = models.CharField(max_length=32, blank=True, default="")
    note = models.TextField(blank=True, default="")
    attendance_decision = models.CharField(max_length=32, blank=True, default="")
    snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_work_log_review_events"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["employee_user_id", "work_date"], name="idx_crm_log_review_emp_date")]


class CrmWorkLogContactResolution(models.Model):
    customer = models.ForeignKey(CrmCustomer, on_delete=models.CASCADE, related_name="work_log_contact_resolutions")
    source_key = models.CharField(max_length=80)
    target = models.ForeignKey(CrmCustomerContact, on_delete=models.SET_NULL, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_work_log_contact_resolutions"
        indexes = [models.Index(fields=["customer", "source_key"], name="idx_worklog_contact_resolution")]


class CrmWorkLogCompanyRating(models.Model):
    customer = models.OneToOneField(CrmCustomer, primary_key=True, on_delete=models.CASCADE, related_name="work_log_rating")
    profile = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)
    updated_by = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_work_log_company_ratings"


class CrmWorkLogConsultation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    work_log = models.ForeignKey(CrmWorkLog, on_delete=models.CASCADE, related_name="consultations")
    text = models.TextField()
    question = models.ForeignKey(CrmQuestionAnswer, null=True, blank=True, on_delete=models.SET_NULL)
    created_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_work_log_consultations"
        ordering = ["created_at", "id"]


class CrmWorkLogCustomerRegistration(models.Model):
    """One customer's registration for one employee's daily log, with many check-ins."""
    work_log = models.ForeignKey(CrmWorkLog, on_delete=models.CASCADE, related_name="customer_registrations")
    customer_key = models.CharField(max_length=320)
    detail = models.OneToOneField("CrmWorkLogVisitDetail", on_delete=models.CASCADE, related_name="customer_registration")
    source_visits = models.ManyToManyField(CrmVisit, related_name="customer_registrations", blank=True)

    class Meta:
        db_table = "crm_work_log_customer_registrations"
        constraints = [models.UniqueConstraint(fields=["work_log", "customer_key"], name="uniq_worklog_customer_registration")]


class CrmWorkLogVisitDetail(models.Model):
    """Shared sales activity registration; only offline activities have check-ins."""
    detail_id = models.CharField(max_length=64, primary_key=True)
    activity_type = models.CharField(max_length=16, default="offline", choices=[("offline", "线下拜访"), ("online", "线上交流")])
    work_log = models.ForeignKey(
        CrmWorkLog,
        on_delete=models.CASCADE,
        db_column="work_log_id",
        related_name="visit_details",
    )
    source_visit = models.ForeignKey(
        CrmVisit,
        on_delete=models.SET_NULL,
        db_column="source_visit_id",
        related_name="work_log_details",
        null=True,
        blank=True,
    )
    customer = models.ForeignKey(
        CrmCustomer,
        on_delete=models.SET_NULL,
        db_column="customer_id",
        related_name="work_log_visit_details",
        null=True,
        blank=True,
    )
    customer_name = models.CharField(max_length=255, blank=True, default="")
    source_start_time = models.CharField(max_length=32, blank=True, default="")
    source_end_time = models.CharField(max_length=32, blank=True, default="")
    is_new_customer = models.BooleanField(default=False)
    new_customer_due_date = models.DateField(null=True, blank=True)
    historical_visit_count = models.PositiveIntegerField(default=0)
    object_type = models.CharField(max_length=64, blank=True, default="")
    place = models.TextField(blank=True, default="")
    purpose = models.CharField(max_length=128, blank=True, default="")
    result = models.TextField(blank=True, default="")
    object_record = models.TextField(blank=True, default="")
    discoveries = models.TextField(blank=True, default="")
    problems = models.TextField(blank=True, default="")
    next_actions = models.TextField(blank=True, default="")
    people = models.TextField(blank=True, default="")
    entry_details = models.JSONField(default=dict, blank=True)
    dealer_org = models.JSONField(default=dict, blank=True)
    projects = models.TextField(blank=True, default="")
    current_year_projects = models.JSONField(default=list, blank=True)
    historical_related_projects = models.JSONField(default=list, blank=True)
    dealer_users = models.TextField(blank=True, default="")
    dealer_user_relations = models.JSONField(default=list, blank=True)
    products = models.TextField(blank=True, default="")
    sales_rating = models.CharField(max_length=64, blank=True, default="")
    cooperation_products = models.JSONField(default=list, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    rating_reason = models.TextField(blank=True, default="")
    rating_scores = models.JSONField(default=dict, blank=True)
    custom_dimensions = models.JSONField(default=list, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_work_log_visit_details"
        ordering = ["sort_order", "created_at", "detail_id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(activity_type__in=["offline", "online"]), name="chk_worklog_activity_type"),
            models.CheckConstraint(condition=models.Q(activity_type="offline") | models.Q(source_visit__isnull=True), name="chk_online_without_checkin"),
            models.UniqueConstraint(
                fields=["work_log", "source_visit"],
                condition=models.Q(source_visit__isnull=False),
                name="uniq_worklog_source_visit",
            ),
        ]
        indexes = [
            models.Index(fields=["work_log", "sort_order"], name="idx_worklog_detail_order"),
            models.Index(fields=["customer", "work_log"], name="idx_worklog_detail_cust"),
        ]


class CrmWorkLogAttachment(models.Model):
    attachment_id = models.CharField(max_length=64, primary_key=True)
    work_log = models.ForeignKey(
        CrmWorkLog,
        on_delete=models.CASCADE,
        db_column="work_log_id",
        related_name="attachments",
    )
    visit_detail = models.ForeignKey(
        CrmWorkLogVisitDetail,
        on_delete=models.CASCADE,
        db_column="visit_detail_id",
        related_name="attachments",
        null=True,
        blank=True,
    )
    section = models.CharField(max_length=32, blank=True, default="other")
    slot_key = models.CharField(max_length=128, blank=True, default="")
    original_name = models.CharField(max_length=255)
    stored_path = models.CharField(max_length=512, unique=True)
    content_type = models.CharField(max_length=128, blank=True, default="")
    file_size = models.PositiveBigIntegerField(default=0)
    uploaded_by = models.CharField(max_length=64, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_work_log_attachments"
        ordering = ["uploaded_at", "attachment_id"]
        indexes = [
            models.Index(fields=["work_log", "uploaded_at"], name="idx_worklog_attach_log"),
            models.Index(fields=["visit_detail", "uploaded_at"], name="idx_worklog_attach_detail"),
            models.Index(fields=["visit_detail", "slot_key"], name="idx_worklog_attach_slot"),
        ]


class CrmWorkLogReportTarget(models.Model):
    work_log = models.ForeignKey(
        CrmWorkLog,
        on_delete=models.CASCADE,
        db_column="work_log_id",
        related_name="report_targets",
    )
    target_user_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)
    reply = models.TextField(blank=True, default="")
    replied_at = models.DateTimeField(null=True, blank=True)
    owner_reply_read_at = models.DateTimeField(null=True, blank=True)
    owner_opinion = models.TextField(blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_work_log_report_targets"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["work_log", "target_user_id"],
                name="uniq_worklog_report_target",
            ),
        ]
        indexes = [
            models.Index(fields=["target_user_id", "read_at"], name="idx_worklog_target_read"),
            models.Index(fields=["work_log", "target_user_id"], name="idx_worklog_target_log"),
            models.Index(fields=["work_log", "owner_reply_read_at"], name="idx_worklog_owner_unread"),
        ]


class CrmWorkbenchActivity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_user_id = models.CharField(max_length=64, db_index=True)
    scope = models.CharField(max_length=16, choices=[("company", "公司活动"), ("personal", "个人活动")])
    activity_type = models.CharField(max_length=60)
    title = models.CharField(max_length=240)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=300, blank=True, default="")
    organizer = models.CharField(max_length=240, blank=True, default="")
    description = models.TextField(blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_workbench_activities"
        ordering = ["-start_at", "id"]


class CrmWorkbenchActivityRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    activity = models.ForeignKey(CrmWorkbenchActivity, on_delete=models.CASCADE, related_name="records")
    author_user_id = models.CharField(max_length=64, db_index=True)
    participants = models.TextField(blank=True, default="")
    process = models.TextField(blank=True, default="")
    outcome = models.TextField(blank=True, default="")
    follow_up = models.TextField(blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_workbench_activity_records"
        ordering = ["-updated_at", "id"]
        constraints = [models.UniqueConstraint(fields=["activity", "author_user_id"], name="uniq_crm_activity_author")]


class CrmWorkbenchActivityAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    record = models.ForeignKey(CrmWorkbenchActivityRecord, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to="crm/workbench_activities/%Y/%m/", max_length=255)
    name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128)
    size = models.PositiveIntegerField()

    class Meta:
        db_table = "crm_workbench_activity_attachments"
        ordering = ["id"]
