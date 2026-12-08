import uuid

from django.db import models


class ExternalPerson(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=128)
    phone = models.CharField(max_length=64)
    technical_resources = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by_user_id = models.CharField(max_length=64)
    updated_by_user_id = models.CharField(max_length=64)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")

    @property
    def user_id(self):
        return f"external:{self.pk}"

    class Meta:
        app_label = "dev_management_api"
        db_table = "external_people"
        ordering = ["name", "id"]
        constraints = [models.UniqueConstraint(
            fields=["phone"], condition=models.Q(deleted_at__isnull=True),
            name="uniq_live_external_phone",
        )]


class AppPermissionRuleManager(models.Manager):
    """Keep the legacy constructor names working during the API transition."""

    def create(self, **kwargs):
        aliases = {
            "permission": "permission_code",
            "target_name": "target_name_snapshot",
            "created_by": "created_by_user_id",
        }
        for old_name, new_name in aliases.items():
            if old_name in kwargs and new_name not in kwargs:
                kwargs[new_name] = kwargs.pop(old_name)
        return super().create(**kwargs)


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    PERMISSION_PROJECT_ADMIN = "project_admin"
    PERMISSION_CODES = (
        PERMISSION_PROJECT_ADMIN,
    )
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "总管理"),
        (PERMISSION_PROJECT_ADMIN, "项目管理"),
    ]
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "成员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除成员"),
    ]

    permission_code = models.CharField(max_length=64, choices=PERMISSION_CHOICES)
    scope_type = models.CharField(max_length=32, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = AppPermissionRuleManager()

    @property
    def permission(self):
        return self.permission_code

    @property
    def target_name(self):
        return self.target_name_snapshot

    @property
    def created_by(self):
        return self.created_by_user_id

    class Meta:
        app_label = "dev_management_api"
        db_table = "app_permission_rules"
        ordering = ["permission_code", "scope_type", "sort_order", "target_name_snapshot", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission_code", "scope_type", "target_id"],
                name="uniq_app_perm_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission_code", "scope_type"], name="idx_app_perm_scope"),
            models.Index(fields=["target_id"], name="idx_app_perm_target"),
        ]


class AppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "app_configuration_revisions"
        ordering = ["key"]


class AppGeneralConfiguration(models.Model):
    SINGLETON_PK = 1

    id = models.PositiveSmallIntegerField(primary_key=True, default=SINGLETON_PK, editable=False)
    version_attachment_retention_enabled = models.BooleanField(default=False)
    retained_version_count = models.PositiveIntegerField(default=50)
    revision = models.PositiveBigIntegerField(default=1)
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "app_general_configuration"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="chk_dev_general_singleton",
            ),
            models.CheckConstraint(
                condition=models.Q(retained_version_count__gte=1, retained_version_count__lte=10000),
                name="chk_dev_retained_versions",
            ),
        ]


class AppUserPreference(models.Model):
    DEFAULT_CANVAS_BACKGROUND_GRAY = 241

    user_id = models.CharField(max_length=64, primary_key=True)
    canvas_background_gray = models.PositiveSmallIntegerField(default=DEFAULT_CANVAS_BACKGROUND_GRAY)
    canvas_grid_enabled = models.BooleanField(default=True)
    requirement_tree_settings = models.JSONField(default=dict, blank=True)
    revision = models.PositiveBigIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "app_user_preferences"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(canvas_background_gray__gte=0, canvas_background_gray__lte=255),
                name="chk_dev_canvas_gray",
            ),
        ]


__all__ = [
    "ExternalPerson",
    "AppConfigurationRevision",
    "AppGeneralConfiguration",
    "AppPermissionRule",
    "AppPermissionRuleManager",
    "AppUserPreference",
]
