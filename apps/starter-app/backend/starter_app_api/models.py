from django.db import models


class StarterAppPermissionRule(models.Model):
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
        db_table = "starter_app_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission", "scope_type", "target_id"],
                name="uniq_starter_perm_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission", "scope_type"], name="idx_starter_perm_scope"),
        ]


class StarterAppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "starter_app_configuration_revisions"
        ordering = ["key"]


class StarterAppExampleRecord(models.Model):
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
        db_table = "starter_app_example_records"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["searchable_choice"], name="idx_starter_ex_search"),
            models.Index(fields=["single_choice"], name="idx_starter_ex_single"),
            models.Index(fields=["deleted_at"], name="idx_starter_ex_deleted"),
        ]


class StarterAppExampleHistory(models.Model):
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_RESTORE = "restore"

    ACTION_CHOICES = [
        (ACTION_UPDATE, "编辑"),
        (ACTION_DELETE, "删除"),
        (ACTION_RESTORE, "恢复"),
    ]

    record = models.ForeignKey(
        StarterAppExampleRecord,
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
        db_table = "starter_app_example_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["action"], name="idx_starter_hist_action"),
            models.Index(fields=["record", "created_at"], name="idx_starter_hist_record"),
        ]
