from datetime import date

from django.db import models


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "管理员权限"),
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


class ProcurementAnnouncement(models.Model):
    FIRST_TYPE_FORECAST = "采购预告"
    FIRST_TYPE_NOTICE = "采购公告"
    FIRST_TYPE_RESULT = "采购结果"
    FIRST_TYPE_CHOICES = [
        (FIRST_TYPE_FORECAST, FIRST_TYPE_FORECAST),
        (FIRST_TYPE_NOTICE, FIRST_TYPE_NOTICE),
        (FIRST_TYPE_RESULT, FIRST_TYPE_RESULT),
    ]

    announcement_id = models.CharField(max_length=128, primary_key=True)
    source = models.CharField(max_length=32, default="乐采")
    subscription_name = models.CharField(max_length=128, blank=True, default="")
    title = models.TextField(blank=True, default="")
    project_code = models.CharField(max_length=128, blank=True, default="")
    project_name = models.TextField(blank=True, default="")
    purchaser_org_name = models.TextField(blank=True, default="")
    bid_supplier_org_name = models.TextField(blank=True, default="")
    purchase_way_name = models.CharField(max_length=128, blank=True, default="")
    first_ann_type_name = models.CharField(
        max_length=64,
        choices=FIRST_TYPE_CHOICES,
        blank=True,
        default="",
    )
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
    source_content_raw = models.TextField(blank=True, default="")
    content_is_full = models.BooleanField(default=False)
    content_fetched_at = models.DateTimeField(null=True, blank=True)
    content_backfill_attempted_on = models.DateField(db_default=date.min, editable=False)
    source_imported_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "procurement_announcements"
        ordering = ["-released_time", "announcement_id"]
        indexes = [
            models.Index(fields=["first_ann_type_name", "released_time"], name="idx_pi_type_time"),
            models.Index(fields=["province_name", "released_time"], name="idx_pi_province_time"),
            models.Index(fields=["content_is_full", "released_time"], name="idx_pi_content_time"),
            models.Index(fields=["source_imported_at"], name="idx_pi_source_import"),
            models.Index(
                fields=["content_backfill_attempted_on", "-released_time", "announcement_id"],
                name="idx_pi_content_backfill",
                condition=models.Q(content=""),
            ),
        ]


class ProcurementSourceGroup(models.Model):
    subscription_name = models.CharField(max_length=128, primary_key=True)
    api_key = models.CharField(max_length=128)
    key_rotated_at = models.DateTimeField(null=True, blank=True)
    key_rotated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "procurement_source_groups"
        ordering = ["subscription_name"]
