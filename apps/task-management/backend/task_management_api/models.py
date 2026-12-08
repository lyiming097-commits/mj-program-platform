import hashlib
from pathlib import Path
import uuid

from django.db import models
from django.utils import timezone

from .task_document_models import TaskMindMapDocument, TaskMindMapOperation


class TextMindMapDocument(models.Model):
    """One private text map per document; never creates task/node rows."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner_user_id = models.CharField(max_length=64)
    title = models.CharField(max_length=200, default="未命名脑图")
    document = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=0)
    sort_order = models.FloatField(default=0)
    deleted_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "text_mindmap_documents"
        indexes = [models.Index(fields=["owner_user_id", "deleted_at", "sort_order"], name="idx_text_map_owner_order")]


class TextMindMapWriteReceipt(models.Model):
    """Retry receipts also record the effective user and actual operator."""

    document = models.ForeignKey(TextMindMapDocument, on_delete=models.CASCADE)
    operation_id = models.UUIDField()
    actor_user_id = models.CharField(max_length=64)
    owner_user_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    action = models.CharField(max_length=16)
    revision = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "text_mindmap_write_receipts"
        constraints = [models.UniqueConstraint(fields=["document", "operation_id"], name="uniq_text_map_operation")]


class TaskPersonalArchive(models.Model):
    """Private labels and immutable task snapshots, independent of plan positions."""

    owner_user_id = models.CharField(max_length=191, unique=True)
    labels = models.JSONField(default=list)
    records = models.JSONField(default=list)
    version = models.PositiveBigIntegerField(default=0)
    updated_by = models.CharField(max_length=191, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class TaskPersonalArchiveReceipt(models.Model):
    """Permanent retry/audit receipts without duplicate task contents."""

    archive = models.ForeignKey(TaskPersonalArchive, on_delete=models.CASCADE, related_name="receipts")
    request_id = models.UUIDField()
    actor_user_id = models.CharField(max_length=191)
    fingerprint = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    version = models.PositiveBigIntegerField()
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["archive", "request_id"],
            name="uniq_personal_archive_request")]


class TaskPoolState(models.Model):
    """Private withdrawn branches and assignment receipts, never business tasks."""

    owner_user_id = models.CharField(max_length=191, unique=True)
    categories = models.JSONField(default=list)
    seen_assignments = models.JSONField(default=dict)
    task_terms = models.JSONField(default=dict)
    version = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class TaskReminder(models.Model):
    """Independent inbox events; expiry/read/dismiss never change the task."""

    task = models.ForeignKey("TaskItem", on_delete=models.CASCADE, related_name="reminders")
    recipient_user_id = models.CharField(max_length=191)
    source_key = models.CharField(max_length=384)
    event_key = models.CharField(max_length=191)
    reason = models.CharField(max_length=500)
    created_by_user_id = models.CharField(max_length=191)
    actor_user_id = models.CharField(max_length=191)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=16, default="notice")
    milestone_date = models.DateField(null=True, blank=True)
    deadline_date = models.DateField(null=True, blank=True)
    scheduled_role = models.CharField(max_length=16, blank=True, default="")
    response_data = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    dismissed_at = models.DateTimeField(null=True, blank=True)
    read_actor_user_id = models.CharField(max_length=191, blank=True, default="")
    dismissed_actor_user_id = models.CharField(max_length=191, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["recipient_user_id", "source_key", "event_key"],
            name="uniq_task_reminder_event")]
        indexes = [models.Index(fields=["recipient_user_id", "dismissed_at", "expires_at"],
            name="idx_task_reminder_active")]


class TaskTreeOperationReceipt(models.Model):
    """A permanent, content-free tombstone for an acknowledged structure write."""

    user_id = models.CharField(max_length=191)
    actor_id = models.CharField(max_length=191)
    operation_id = models.UUIDField()
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=("user_id", "actor_id", "operation_id"), name="uniq_task_tree_operation")]


def task_attachment_upload_to(_instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    today = timezone.localdate()
    return f"task_attachments/{today:%Y/%m/%d}/{uuid.uuid4().hex}{suffix}"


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


class TaskDepartmentUsageScope(models.Model):
    """App-local eligibility; never changes the authoritative organization or ACL."""
    key = models.CharField(max_length=32, primary_key=True, default="default")
    rules = models.JSONField(default=list)
    revision = models.PositiveBigIntegerField(default=1)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_department_usage_scope"


class TaskDepartmentUsageAudit(models.Model):
    before_rules = models.JSONField(null=True)
    after_rules = models.JSONField(default=list)
    revision = models.PositiveBigIntegerField()
    org_revision = models.PositiveBigIntegerField()
    user_id = models.CharField(max_length=64)
    actor_user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_department_usage_audits"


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


class TaskWorkspace(models.Model):
    """The single business workspace owned by this task-management app."""

    key = models.CharField(max_length=32, unique=True, default="default")
    name = models.CharField(max_length=255, default="公司任务空间")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=255, blank=True, default="")
    revision = models.PositiveBigIntegerField(default=1)
    document_storage_version = models.PositiveSmallIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_workspaces"
        ordering = ["key"]


class TaskDepartment(models.Model):
    """Stable task-domain reference to a department owned by Auth."""

    DIRECTORY_DINGTALK = "dingtalk"
    DIRECTORY_CUSTOM = "custom"
    DIRECTORY_LEGACY = "legacy"
    DIRECTORY_SOURCE_CHOICES = [
        (DIRECTORY_DINGTALK, "钉钉组织架构"),
        (DIRECTORY_CUSTOM, "自定义部门"),
        (DIRECTORY_LEGACY, "历史部门"),
    ]

    name = models.CharField(max_length=255)
    auth_department_id = models.BigIntegerField(null=True, blank=True, unique=True)
    directory_source = models.CharField(
        max_length=16,
        choices=DIRECTORY_SOURCE_CHOICES,
        default=DIRECTORY_LEGACY,
    )
    is_selectable = models.BooleanField(default=False)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="children",
        on_delete=models.PROTECT,
    )
    manager_user_id = models.CharField(max_length=64, blank=True, default="")
    manager_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_departments"
        ordering = ["sort_order", "name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(
                    parent__isnull=True,
                    is_active=True,
                    is_selectable=True,
                ),
                name="uniq_task_department_root_name",
            ),
            models.UniqueConstraint(
                fields=["parent", "name"],
                condition=models.Q(
                    parent__isnull=False,
                    is_active=True,
                    is_selectable=True,
                ),
                name="uniq_task_department_sibling_name",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_selectable=False)
                    | models.Q(is_active=True, directory_source="custom", auth_department_id__isnull=True)
                    | models.Q(
                        is_active=True,
                        directory_source="dingtalk",
                        auth_department_id__isnull=False,
                    )
                ),
                name="task_dept_selectable_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        directory_source="dingtalk",
                        auth_department_id__isnull=False,
                    )
                    | models.Q(
                        directory_source__in=["legacy", "custom"],
                        auth_department_id__isnull=True,
                    )
                ),
                name="task_dept_source_identity",
            ),
        ]
        indexes = [
            models.Index(fields=["parent", "is_active"], name="idx_task_dept_parent"),
            models.Index(fields=["manager_user_id"], name="idx_task_dept_manager"),
            models.Index(
                fields=["directory_source", "is_selectable"],
                name="idx_task_dept_directory",
            ),
        ]


class TaskDepartmentDirectoryState(models.Model):
    """Last enabled Auth organization snapshot materialized into task tables."""

    state_id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    org_revision = models.PositiveBigIntegerField(default=0)
    synced_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_department_directory_state"


class TaskDepartmentMember(models.Model):
    department = models.ForeignKey(
        TaskDepartment,
        related_name="members",
        on_delete=models.CASCADE,
    )
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=255, blank=True, default="")
    role = models.CharField(max_length=64, blank=True, default="成员")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_department_members"
        ordering = ["user_name", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["department", "user_id"],
                name="uniq_task_department_member",
            ),
        ]
        indexes = [
            models.Index(fields=["user_id"], name="idx_task_dept_member_user"),
        ]


class TaskCompanyTreePermission(models.Model):
    """Shared company-tree grants, independent of per-user view preferences."""

    permission_level = models.CharField(max_length=16, choices=[("view", "查看"), ("manage", "管理")])
    scope_type = models.CharField(max_length=16, choices=[("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"), ("excludedEmployee", "剔除人员")])
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "task_company_tree_permissions"
        constraints = [models.UniqueConstraint(
            fields=["scope_type", "target_id"], name="uniq_task_company_tree_permission",
        )]


class TaskDepartmentTreePermission(models.Model):
    """Root grants and persistent opt-outs from organization defaults."""

    department = models.ForeignKey(TaskDepartment, related_name="tree_permissions", on_delete=models.CASCADE)
    permission_level = models.CharField(max_length=16, choices=[("view", "查看"), ("manage", "管理")])
    scope_type = models.CharField(max_length=16, choices=[("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员"), ("excludedEmployee", "剔除人员"), ("excludedDept", "移除默认查看部门"), ("excludedManager", "旧版主管撤销"), ("excludedMember", "撤销本次部门成员默认权限")])
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "task_department_tree_permissions"
        constraints = [models.UniqueConstraint(
            fields=["department", "scope_type", "target_id", "permission_level"], name="uniq_task_dept_tree_permission_level",
        )]


class TaskDepartmentTreePreference(models.Model):
    """Reader-owned visibility, order and placement; never an authorization source."""

    department = models.ForeignKey(TaskDepartment, related_name="tree_preferences", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    sort_order = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    layout_parent_node = models.ForeignKey(
        "TaskTreeNode", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="department_layout_preferences",
    )
    layout_parent_category = models.ForeignKey(
        "TaskCategory", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="department_layout_preferences",
    )
    layout_parent_department = models.ForeignKey(
        TaskDepartment, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="child_department_layout_preferences",
    )
    layout_index = models.PositiveIntegerField(null=True, blank=True)
    layout_version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "task_department_tree_preferences"
        constraints = [models.UniqueConstraint(
            fields=["department", "user_id"], name="uniq_task_dept_tree_preference",
        ), models.CheckConstraint(
            condition=(
                models.Q(layout_parent_node__isnull=True, layout_parent_category__isnull=True)
                | models.Q(layout_parent_node__isnull=True, layout_parent_department__isnull=True)
                | models.Q(layout_parent_category__isnull=True, layout_parent_department__isnull=True)
            ),
            name="task_dept_layout_single_parent",
        )]


class TaskTag(models.Model):
    """Hierarchical task label. Permissions inherit from every ancestor."""

    name = models.CharField(max_length=255)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="children",
        on_delete=models.PROTECT,
    )
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_tags"
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(parent__isnull=True, is_active=True),
                name="uniq_task_tag_root_name",
            ),
            models.UniqueConstraint(
                fields=["parent", "name"],
                condition=models.Q(parent__isnull=False, is_active=True),
                name="uniq_task_tag_sibling_name",
            ),
        ]
        indexes = [
            models.Index(fields=["parent", "is_active"], name="idx_task_tag_parent"),
        ]


class TaskTagPermission(models.Model):
    SCOPE_DEPARTMENT = "department"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_EMPLOYEE, "人员"),
    ]

    tag = models.ForeignKey(
        TaskTag,
        related_name="permissions",
        on_delete=models.CASCADE,
    )
    scope_type = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_tag_permissions"
        ordering = ["scope_type", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tag", "scope_type", "target_id"],
                name="uniq_task_tag_permission",
            ),
        ]
        indexes = [
            models.Index(fields=["tag", "scope_type"], name="idx_task_tag_perm_scope"),
            models.Index(fields=["target_id"], name="idx_task_tag_perm_target"),
        ]


class TaskUserView(models.Model):
    """A user's ordered view tab; custom views also own a separate person tree."""

    owner_user_id = models.CharField(max_length=64)
    key = models.CharField(max_length=16, blank=True, default="")
    name = models.CharField(max_length=60)
    root_name = models.CharField(max_length=80, default="总目录")
    sort_order = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_user_views"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner_user_id", "key"],
                condition=~models.Q(key=""),
                name="uniq_task_user_fixed_view",
            ),
            models.UniqueConstraint(
                fields=["owner_user_id", "name"],
                condition=models.Q(key="", is_deleted=False),
                name="uniq_task_user_custom_view_name",
            ),
        ]


class TaskUserViewPermission(models.Model):
    """Live ACL for a tree and the task contents originally created there."""

    view = models.ForeignKey(TaskUserView, related_name="permissions", on_delete=models.CASCADE)
    permission_level = models.CharField(max_length=16, choices=[("view", "查看"), ("manage", "管理")])
    scope_type = models.CharField(max_length=16, choices=[("department", "部门"), ("departmentSub", "部门及下级"), ("employee", "人员")])
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "task_user_view_permissions"
        constraints = [models.UniqueConstraint(
            fields=["view", "scope_type", "target_id"], name="uniq_task_user_view_permission",
        )]


class TaskUserViewPreference(models.Model):
    """Per-reader display order and visibility for a view owned by someone else."""

    view = models.ForeignKey(TaskUserView, related_name="reader_preferences", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    sort_order = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)

    class Meta:
        db_table = "task_user_view_preferences"
        constraints = [models.UniqueConstraint(
            fields=["view", "user_id"], name="uniq_task_user_view_preference",
        )]


class TaskCategory(models.Model):
    """Plain-text structural container inside one task tree."""

    TREE_COMPANY = "company"
    TREE_DEPARTMENT = "department"
    TREE_PERSON = "person"
    TREE_SCOPE_CHOICES = [
        (TREE_COMPANY, "公司"),
        (TREE_DEPARTMENT, "部门"),
        (TREE_PERSON, "个人"),
    ]

    name = models.TextField()
    name_hash = models.CharField(max_length=64, editable=False, default="")
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="children",
        on_delete=models.PROTECT,
    )
    parent_node = models.ForeignKey(
        "TaskTreeNode",
        null=True,
        blank=True,
        related_name="child_categories",
        on_delete=models.PROTECT,
    )
    tree_scope = models.CharField(
        max_length=16,
        choices=TREE_SCOPE_CHOICES,
        default=TREE_COMPANY,
    )
    tree_department = models.ForeignKey(
        TaskDepartment,
        null=True,
        blank=True,
        related_name="task_categories",
        on_delete=models.PROTECT,
    )
    tree_user_id = models.CharField(max_length=64, blank=True, default="")
    tree_view = models.ForeignKey(
        TaskUserView, null=True, blank=True, related_name="categories", on_delete=models.PROTECT,
    )
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_categories"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name_hash"],
                condition=models.Q(
                    parent__isnull=True,
                    parent_node__isnull=True,
                    is_active=True,
                    tree_scope="company",
                    tree_view__isnull=True,
                ),
                name="uniq_task_cat_company_root",
            ),
            models.UniqueConstraint(
                fields=["tree_department", "name_hash"],
                condition=models.Q(
                    parent__isnull=True,
                    parent_node__isnull=True,
                    is_active=True,
                    tree_scope="department",
                    tree_view__isnull=True,
                ),
                name="uniq_task_cat_dept_root",
            ),
            models.UniqueConstraint(
                fields=["tree_user_id", "name_hash"],
                condition=models.Q(
                    parent__isnull=True,
                    parent_node__isnull=True,
                    is_active=True,
                    tree_scope="person",
                    tree_view__isnull=True,
                ),
                name="uniq_task_cat_person_root",
            ),
            models.UniqueConstraint(
                fields=["tree_view", "name_hash"],
                condition=models.Q(
                    parent__isnull=True,
                    parent_node__isnull=True,
                    is_active=True,
                    tree_view__isnull=False,
                ),
                name="uniq_task_cat_custom_root",
            ),
            models.UniqueConstraint(
                fields=["parent", "name_hash"],
                condition=models.Q(
                    parent__isnull=False,
                    parent_node__isnull=True,
                    is_active=True,
                ),
                name="uniq_task_category_sibling_name",
            ),
            models.UniqueConstraint(
                fields=["parent_node", "name_hash"],
                condition=models.Q(
                    parent__isnull=True,
                    parent_node__isnull=False,
                    is_active=True,
                ),
                name="uniq_task_cat_node_sibling",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(parent__isnull=True)
                    | models.Q(parent_node__isnull=True)
                ),
                name="task_cat_single_parent",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        tree_scope="company",
                        tree_department__isnull=True,
                        tree_user_id="",
                        tree_view__isnull=True,
                    )
                    | models.Q(
                        tree_scope="department",
                        tree_department__isnull=False,
                        tree_user_id="",
                        tree_view__isnull=True,
                    )
                    | (
                        models.Q(
                            tree_scope="person",
                            tree_department__isnull=True,
                        )
                        & ~models.Q(tree_user_id="")
                    )
                ),
                name="valid_task_category_tree_scope",
            ),
        ]
        indexes = [
            models.Index(fields=["parent", "is_active"], name="idx_task_category_parent"),
            models.Index(
                fields=["parent_node", "is_active"],
                name="idx_task_cat_parent_node",
            ),
            models.Index(
                fields=["tree_scope", "tree_department", "is_active"],
                name="idx_task_cat_tree_dept",
            ),
            models.Index(
                fields=["tree_scope", "tree_user_id", "is_active"],
                name="idx_task_cat_tree_user",
            ),
        ]

    def save(self, *args, **kwargs):
        self.name_hash = hashlib.sha256(str(self.name or "").encode("utf-8")).hexdigest()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "name_hash" not in update_fields:
            kwargs["update_fields"] = [*update_fields, "name_hash"]
        return super().save(*args, **kwargs)


class TaskCategoryPermission(models.Model):
    """Legacy category ACL rows kept only for migration compatibility.

    Runtime authorization no longer reads or writes this model. Keeping the
    historical table for now avoids coupling this behavior change to a
    destructive production migration.
    """
    LEVEL_VIEW = "view"
    LEVEL_MANAGE = "manage"
    LEVEL_CHOICES = [
        (LEVEL_VIEW, "查看权限"),
        (LEVEL_MANAGE, "管理权限"),
    ]
    SCOPE_DEPARTMENT = "department"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_EMPLOYEE, "人员"),
    ]

    category = models.ForeignKey(
        TaskCategory,
        related_name="permissions",
        on_delete=models.CASCADE,
    )
    permission_level = models.CharField(max_length=16, choices=LEVEL_CHOICES)
    scope_type = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_category_permissions"
        ordering = ["permission_level", "scope_type", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "scope_type", "target_id"],
                name="uniq_task_category_permission",
            ),
        ]
        indexes = [
            models.Index(fields=["category", "scope_type"], name="idx_task_category_perm_scope"),
            models.Index(fields=["target_id"], name="idx_task_category_perm_target"),
        ]


class TaskItem(models.Model):
    PLANNING_HORIZON_SHORT = "short"
    PLANNING_HORIZON_LONG = "long"
    PLANNING_HORIZON_CHOICES = [
        (PLANNING_HORIZON_SHORT, "短期"),
        (PLANNING_HORIZON_LONG, "长期"),
    ]
    ORIGIN_COMPANY = "company"
    ORIGIN_DEPARTMENT = "department"
    ORIGIN_PERSON = "person"
    ORIGIN_CHOICES = [
        (ORIGIN_COMPANY, "公司"),
        (ORIGIN_DEPARTMENT, "部门"),
        (ORIGIN_PERSON, "个人"),
    ]

    WORKFLOW_STAGE_PROCESSING = "processing"
    WORKFLOW_STAGE_PENDING_CONFIRMATION = "pending_confirmation"
    WORKFLOW_STAGE_COMPLETED = "completed"
    WORKFLOW_STAGE_TERMINATED = "terminated"
    WORKFLOW_STAGE_CHOICES = [
        (WORKFLOW_STAGE_PROCESSING, "进行中"),
        (WORKFLOW_STAGE_PENDING_CONFIRMATION, "待确认"),
        (WORKFLOW_STAGE_COMPLETED, "已完成"),
        (WORKFLOW_STAGE_TERMINATED, "已终止"),
    ]
    PENDING_ACTION_COMPLETE = "complete"
    PENDING_ACTION_TERMINATE = "terminate"
    PENDING_ACTION_CHOICES = [
        (PENDING_ACTION_COMPLETE, "完成确认"),
        (PENDING_ACTION_TERMINATE, "终止确认"),
    ]

    # Shared content is independent from its occurrence's presentation. A
    # plain label acquires task fields only when first promoted to a task.
    is_task = models.BooleanField(default=True, db_index=True)
    # External rows are normalized source-owned summaries, never local originals.
    record_origin = models.CharField(max_length=8, default="local", choices=[
        ("local", "本地"), ("external", "外来")], db_index=True, editable=False)
    content = models.TextField()
    detail_html = models.TextField(blank=True, default="")
    detail_text = models.TextField(blank=True, default="")
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="children",
        on_delete=models.SET_NULL,
    )
    tag = models.ForeignKey(
        TaskTag,
        null=True,
        blank=True,
        related_name="tasks",
        on_delete=models.SET_NULL,
    )
    category = models.ForeignKey(
        TaskCategory,
        null=True,
        blank=True,
        related_name="tasks",
        on_delete=models.PROTECT,
    )
    origin_scope = models.CharField(max_length=16, choices=ORIGIN_CHOICES)
    origin_department = models.ForeignKey(
        TaskDepartment,
        null=True,
        blank=True,
        related_name="sent_tasks",
        on_delete=models.SET_NULL,
    )
    tree_scope = models.CharField(
        max_length=16,
        choices=ORIGIN_CHOICES,
        default=ORIGIN_COMPANY,
    )
    tree_department = models.ForeignKey(
        TaskDepartment,
        null=True,
        blank=True,
        related_name="tree_tasks",
        on_delete=models.PROTECT,
    )
    tree_user_id = models.CharField(max_length=64, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    assignee_user_id = models.CharField(max_length=64, blank=True, default="")
    assignee_user_name = models.CharField(max_length=255, blank=True, default="")
    assignee_department = models.ForeignKey(
        TaskDepartment, null=True, blank=True, related_name="assigned_tasks", on_delete=models.PROTECT,
    )
    assignee_department_name = models.CharField(max_length=255, blank=True, default="")
    start_date = models.DateField(default=timezone.localdate, null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True, editable=False)
    timeline_history = models.JSONField(default=list, blank=True)
    estimated_completion_date = models.DateField(
        default=None,
        null=True,
        blank=True,
    )
    estimated_completion_set_at = models.DateTimeField(null=True, blank=True, editable=False)
    # The existing estimated_completion_date remains the initiator's required
    # deadline for compatibility. Receiver promises never silently replace it.
    promised_completion_date = models.DateField(null=True, blank=True, editable=False)
    pending_deadline_extension = models.ForeignKey("TaskDeadlineExtension", null=True, blank=True,
        related_name="+", on_delete=models.SET_NULL, editable=False)
    pending_leader_intervention = models.ForeignKey("TaskLeaderIntervention", null=True, blank=True,
        related_name="+", on_delete=models.SET_NULL, editable=False)
    # Only the last unhandled workflow submission may be withdrawn. This is a
    # workflow checkpoint, never a snapshot of task content, dates or assignees.
    workflow_withdrawal = models.JSONField(default=dict, blank=True, editable=False)
    planning_horizon = models.CharField(
        max_length=5, choices=PLANNING_HORIZON_CHOICES,
        default=PLANNING_HORIZON_SHORT,
    )
    planning_horizon_manual = models.BooleanField(default=False)
    planning_horizon_first_due_checked = models.BooleanField(default=False)
    planning_horizon_auto_applied = models.BooleanField(default=False)
    planning_horizon_changed_at = models.DateTimeField(null=True, blank=True)
    task_labels = models.JSONField(default=list, blank=True)
    completion_confirmation_required = models.BooleanField(default=False)
    acceptance_state = models.CharField(max_length=24, default="pending_acceptance", editable=False,
        choices=[("pending_acceptance", "待接收"), ("accepted", "已接收")])
    accepted_at = models.DateTimeField(null=True, blank=True, editable=False)
    accepted_by_user_id = models.CharField(max_length=64, blank=True, default="", editable=False)
    accepted_by_name = models.CharField(max_length=255, blank=True, default="", editable=False)
    workflow_stage = models.CharField(
        max_length=32,
        choices=WORKFLOW_STAGE_CHOICES,
        blank=True,
        default=WORKFLOW_STAGE_PROCESSING,
        db_index=True,
    )
    # Global task state, shared by every occurrence. Keep the terminal outcome
    # so archiving neither changes completion history nor loses its card colour.
    is_archived = models.BooleanField(default=False, editable=False)
    pending_action = models.CharField(
        max_length=16,
        choices=PENDING_ACTION_CHOICES,
        blank=True,
        default="",
    )
    pending_abandon_record = models.ForeignKey(
        "TaskProcessRecord",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )
    origin_user_id = models.CharField(max_length=64)
    origin_user_name = models.CharField(max_length=255, blank=True, default="")
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    # Immutable creation provenance, independent of every movable tree position.
    personal_work_owner_id = models.CharField(max_length=64, blank=True, default="", editable=False, db_index=True)
    # Immutable authorization namespace. Its live ACL, never an occurrence's
    # current parent or a copied list of people, controls shared task content.
    source_scope = models.CharField(max_length=16, blank=True, default="", editable=False)
    source_department = models.ForeignKey(TaskDepartment, null=True, blank=True,
        related_name="source_tasks", on_delete=models.PROTECT, editable=False)
    source_user_id = models.CharField(max_length=64, blank=True, default="", editable=False)
    source_view = models.ForeignKey(TaskUserView, null=True, blank=True,
        related_name="source_tasks", on_delete=models.PROTECT, editable=False)
    original_node = models.ForeignKey("TaskTreeNode", null=True, blank=True,
        related_name="original_for_tasks", on_delete=models.SET_NULL, editable=False)
    original_todo_category = models.ForeignKey("TaskTodoCategory", null=True, blank=True,
        related_name="original_for_tasks", on_delete=models.SET_NULL, editable=False)
    original_document = models.ForeignKey(TaskMindMapDocument, null=True, blank=True,
        related_name="original_tasks", on_delete=models.PROTECT, editable=False)
    original_document_node_id = models.CharField(max_length=191, blank=True, default="", editable=False)
    created_by_name = models.CharField(max_length=255, blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    is_deleted = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_items"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["origin_scope", "origin_user_id"], name="idx_task_origin_user"),
            models.Index(fields=["origin_department", "origin_scope"], name="idx_task_origin_dept"),
            models.Index(fields=["parent", "is_deleted"], name="idx_task_parent_deleted"),
            models.Index(fields=["tag", "is_deleted"], name="idx_task_tag_deleted"),
            models.Index(fields=["category", "is_deleted"], name="idx_task_category_deleted"),
            models.Index(fields=["is_deleted", "updated_at"], name="idx_task_active_updated"),
            models.Index(
                fields=["tree_scope", "tree_department", "is_deleted"],
                name="idx_task_tree_dept",
            ),
            models.Index(
                fields=["tree_scope", "tree_user_id", "is_deleted"],
                name="idx_task_tree_user",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        tree_scope="company",
                        tree_department__isnull=True,
                        tree_user_id="",
                    )
                    | models.Q(
                        tree_scope="department",
                        tree_department__isnull=False,
                        tree_user_id="",
                    )
                    | (
                        models.Q(
                            tree_scope="person",
                            tree_department__isnull=True,
                        )
                        & ~models.Q(tree_user_id="")
                    )
                ),
                name="valid_task_item_tree_scope",
            ),
            models.UniqueConstraint(
                fields=["original_document", "original_document_node_id"],
                condition=models.Q(original_document__isnull=False),
                name="uniq_task_original_document_node",
            ),
            models.CheckConstraint(
                condition=(models.Q(original_document__isnull=True, original_document_node_id="")
                    | (models.Q(original_document__isnull=False) & ~models.Q(original_document_node_id=""))),
                name="valid_task_document_original",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        workflow_stage="pending_confirmation",
                        pending_action__in=["complete", "terminate"],
                    )
                    | (
                        ~models.Q(workflow_stage="pending_confirmation")
                        & models.Q(pending_action="")
                    )
                ),
                name="valid_task_pending_action",
            ),
            models.CheckConstraint(
                condition=models.Q(is_archived=False) | models.Q(
                    is_task=True, workflow_stage__in=["completed", "terminated"],
                ),
                name="archived_task_is_terminal",
            ),
            models.CheckConstraint(
                condition=models.Q(is_task=True) | models.Q(
                    workflow_stage="", pending_action="", start_date__isnull=True,
                    estimated_completion_date__isnull=True, assignee_user_id="",
                ),
                name="plain_content_has_no_task_state",
            ),
        ]


    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        acceptance_fields = ("assignee_user_id", "assignee_department_id", "is_task")
        if all(name in field_names for name in acceptance_fields):
            instance._loaded_acceptance_assignment = tuple(values[field_names.index(name)] for name in acceptance_fields)
        if "estimated_completion_date" in field_names:
            instance._loaded_due_date = values[field_names.index("estimated_completion_date")]
        if "start_date" in field_names:
            instance._loaded_start_date = values[field_names.index("start_date")]
        if "workflow_stage" in field_names:
            instance._loaded_workflow_stage = values[field_names.index("workflow_stage")]
        return instance

    def refresh_from_db(self, using=None, fields=None, **kwargs):
        super().refresh_from_db(using=using, fields=fields, **kwargs)
        if fields is None or "estimated_completion_date" in fields:
            self._loaded_due_date = self.estimated_completion_date
        if fields is None or "start_date" in fields:
            self._loaded_start_date = self.start_date
        if fields is None or "workflow_stage" in fields:
            self._loaded_workflow_stage = self.workflow_stage
        if fields is None:
            self._loaded_acceptance_assignment = (self.assignee_user_id, self.assignee_department_id, self.is_task)
        else:
            from .task_acceptance import ASSIGNMENT_COLUMNS
            previous = getattr(self, "_loaded_acceptance_assignment", None)
            if previous is not None:
                refreshed = set(fields)
                if "assignee_department" in refreshed:
                    refreshed.add("assignee_department_id")
                self._loaded_acceptance_assignment = tuple(
                    self.__dict__[name] if name in refreshed else previous[index]
                    for index, name in enumerate(ASSIGNMENT_COLUMNS))

    def save(self, *args, **kwargs):
        updates = set(kwargs["update_fields"]) if kwargs.get("update_fields") is not None else None
        if updates == set():
            return super().save(*args, **kwargs)
        if self._state.adding or updates is None or "workflow_stage" in updates:
            effective_stage = self.workflow_stage
        else:
            if not hasattr(self, "_loaded_workflow_stage"):
                self._loaded_workflow_stage = type(self).objects.using(self._state.db).values_list(
                    "workflow_stage", flat=True).get(pk=self.pk)
            effective_stage = self._loaded_workflow_stage
        from .task_acceptance import synchronize_assignment
        saved_assignment = synchronize_assignment(self, updates, workflow_stage=effective_stage)
        if updates is None or "workflow_stage" in updates:
            effective_stage = self.workflow_stage
        date_fields = {"start_date": "_loaded_start_date", "estimated_completion_date": "_loaded_due_date"}
        dates_written = set(date_fields) if self._state.adding or updates is None else set(date_fields).intersection(updates)
        if dates_written:
            effective_dates = {}
            for name, loaded_name in date_fields.items():
                if name in dates_written:
                    value = self._meta.get_field(name).to_python(getattr(self, name))
                    setattr(self, name, value)
                else:
                    if not hasattr(self, loaded_name):
                        setattr(self, loaded_name, type(self).objects.using(self._state.db).values_list(
                            name, flat=True).get(pk=self.pk))
                    value = getattr(self, loaded_name)
                effective_dates[name] = value
            start, due = effective_dates["start_date"], effective_dates["estimated_completion_date"]
            if start and due and start > due:
                self.estimated_completion_date = None
                if updates is not None:
                    updates.add("estimated_completion_date")
        due_written = self._state.adding or updates is None or "estimated_completion_date" in updates
        if due_written and not self._state.adding and not hasattr(self, "_loaded_due_date"):
            self._loaded_due_date = type(self).objects.using(self._state.db).values_list(
                "estimated_completion_date", flat=True).get(pk=self.pk)
        previous_due = getattr(self, "_loaded_due_date", None)
        due_changed = due_written and (self._state.adding or self.estimated_completion_date != previous_due)
        if due_changed and self.is_task and self.estimated_completion_date and not previous_due:
            self.estimated_completion_set_at = timezone.now()
            if updates is not None:
                updates.add("estimated_completion_set_at")
        elif due_written and not self.estimated_completion_date and self.estimated_completion_set_at is not None:
            self.estimated_completion_set_at = None
            if updates is not None:
                updates.add("estimated_completion_set_at")
        # Short/long is only a manual label. Retain legacy auto-classification
        # fields for compatibility, but no date write may change the label.
        if effective_stage not in {self.WORKFLOW_STAGE_COMPLETED, self.WORKFLOW_STAGE_TERMINATED}:
            if self.is_archived:
                self.is_archived = False
                if updates is not None:
                    updates.add("is_archived")
            if self.ended_at is not None:
                self.ended_at = None
                if updates is not None:
                    updates.add("ended_at")
        elif self.ended_at is None and self.record_origin != "external":
            # Freeze imported terminal work before an ordinary edit changes
            # updated_at. Normal workflow transitions supply the record time.
            terminal_at = getattr(self, "todo_terminal_at", None)
            if terminal_at is None and not self._state.adding:
                terminal_at = self.process_records.filter(to_stage=effective_stage).exclude(
                    from_stage=models.F("to_stage")).order_by("-created_at", "-id").values_list(
                        "created_at", flat=True).first()
            self.ended_at = terminal_at or self.updated_at or timezone.now()
            if updates is not None:
                updates.add("ended_at")
        if updates is not None:
            kwargs["update_fields"] = updates
        result = super().save(*args, **kwargs)
        self._loaded_workflow_stage = effective_stage
        if saved_assignment is not None:
            self._loaded_acceptance_assignment = saved_assignment
        if due_written:
            self._loaded_due_date = self.estimated_completion_date
        if "start_date" in dates_written:
            self._loaded_start_date = self.start_date
        return result


class ExternalTaskBinding(models.Model):
    task = models.OneToOneField(TaskItem, related_name="external_binding", on_delete=models.PROTECT)
    app_id = models.CharField(max_length=50)
    external_id = models.CharField(max_length=191)
    source_version = models.PositiveBigIntegerField(default=0)
    source_status = models.CharField(max_length=32, blank=True, default="")
    source_status_label = models.CharField(max_length=128, blank=True, default="")
    fingerprint = models.CharField(max_length=64, blank=True, default="")
    deleted = models.BooleanField(default=False)
    source_created_at = models.DateTimeField(null=True, blank=True)
    source_updated_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_external_bindings"
        constraints = [models.UniqueConstraint(fields=["app_id", "external_id"], name="unique_external_task")]


class ExternalTaskAccess(models.Model):
    binding = models.ForeignKey(ExternalTaskBinding, related_name="access_grants", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    access_version = models.PositiveBigIntegerField()
    task_version = models.PositiveBigIntegerField(default=0)
    can_view = models.BooleanField(default=False)
    capabilities = models.JSONField(default=dict)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "task_external_access"
        constraints = [models.UniqueConstraint(fields=["binding", "user_id", "actor_id"], name="unique_external_access")]
        indexes = [models.Index(fields=["user_id", "actor_id", "expires_at"], name="idx_external_access_user")]


class ExternalTaskSyncState(models.Model):
    app_id = models.CharField(max_length=50)
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    cursor = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=0)
    synced_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "task_external_sync_states"
        constraints = [models.UniqueConstraint(fields=["app_id", "user_id", "actor_id"], name="unique_external_sync")]


class ExternalTaskOperation(models.Model):
    id = models.UUIDField(primary_key=True)
    binding = models.ForeignKey(ExternalTaskBinding, related_name="operations", on_delete=models.PROTECT)
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    expected_version = models.PositiveBigIntegerField()
    command = models.JSONField()
    state = models.CharField(max_length=16, default="pending")
    result_code = models.CharField(max_length=64, blank=True, default="")
    result_version = models.PositiveBigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_external_operations"


class TaskTodoCategory(models.Model):
    """Stable label identities and the legacy template retained for migration."""

    owner_user_id = models.CharField(max_length=64)
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="children",
        on_delete=models.CASCADE,
    )
    parent_task = models.ForeignKey(
        TaskItem,
        null=True,
        blank=True,
        related_name="todo_child_categories",
        on_delete=models.CASCADE,
    )
    name = models.TextField()
    name_hash = models.CharField(max_length=64, editable=False, default="")
    sort_order = models.PositiveIntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_todo_categories"
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(parent__isnull=True) | models.Q(parent_task__isnull=True),
                name="single_task_todo_cat_parent",
            ),
        ]
        indexes = [
            models.Index(
                fields=["owner_user_id", "is_deleted", "sort_order"],
                name="idx_task_todo_cat_owner",
            ),
        ]

    def save(self, *args, **kwargs):
        self.name_hash = hashlib.sha256(str(self.name or "").encode("utf-8")).hexdigest()
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "name_hash" not in update_fields:
            kwargs["update_fields"] = [*update_fields, "name_hash"]
        return super().save(*args, **kwargs)


class TaskTodoTimelineVersion(models.Model):
    """A collection tree and independent daily arrangements; old snapshots stay archived."""

    owner_user_id = models.CharField(max_length=64)
    effective_date = models.DateField()
    categories = models.JSONField(default=list)
    assignments = models.JSONField(default=dict)
    # Private placements in this collection or this particular daily arrangement.
    task_placements = models.JSONField(default=dict)
    date_only = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_todo_timeline_versions"
        ordering = ["effective_date", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner_user_id", "effective_date"],
                condition=models.Q(is_archived=False),
                name="uniq_task_todo_active_date",
            ),
        ]


class TaskTodoTimelineCursor(models.Model):
    owner_user_id = models.CharField(max_length=64, unique=True)
    started_on = models.DateField()
    rolled_through = models.DateField()
    arrangements_enabled = models.BooleanField(default=False)

    class Meta:
        db_table = "task_todo_timeline_cursors"


class TaskTodoCategoryAssignment(models.Model):
    """A private timeline classification for one visible shared task."""

    owner_user_id = models.CharField(max_length=64)
    task = models.ForeignKey(
        TaskItem,
        related_name="todo_category_assignments",
        on_delete=models.CASCADE,
    )
    category = models.ForeignKey(
        TaskTodoCategory,
        related_name="task_assignments",
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_todo_category_assignments"
        constraints = [
            models.UniqueConstraint(
                fields=["owner_user_id", "task"],
                name="uniq_task_todo_category_task",
            ),
        ]
        indexes = [
            models.Index(
                fields=["owner_user_id", "category"],
                name="idx_task_todo_assign_owner",
            ),
        ]


class TaskProcessRecord(models.Model):
    """Append-only processing and workflow audit entry for a shared task."""

    ACTION_CREATED = "created"
    ACTION_ACCEPTED = "accepted"
    ACTION_PROGRESS = "progress"
    ACTION_COMPLETED = "completed"
    ACTION_RETURNED = "returned"
    ACTION_ARCHIVED = "archived"
    ACTION_ABORT_REQUESTED = "abort_requested"
    ACTION_ABORT_APPROVED = "abort_approved"
    ACTION_ABORT_REJECTED = "abort_rejected"
    ACTION_ABORTED_BY_CREATOR = "aborted_by_creator"
    ACTION_RESTARTED = "restarted"
    ACTION_COMPLETED_DIRECTLY = "completed_directly"
    ACTION_WITHDRAWN = "withdrawn"
    ACTION_EXTENSION_WITHDRAWN = "extension_withdrawn"
    ACTION_TASK_ARCHIVED = "task_archived"
    ACTION_TASK_UNARCHIVED = "task_unarchived"
    ACTION_CHOICES = [
        (ACTION_CREATED, "发起任务"),
        (ACTION_ACCEPTED, "确认接收"),
        (ACTION_PROGRESS, "登记处理"),
        (ACTION_COMPLETED, "提交完成"),
        (ACTION_RETURNED, "退回处理"),
        (ACTION_ARCHIVED, "确认完成"),
        (ACTION_ABORT_REQUESTED, "申请终止"),
        (ACTION_ABORT_APPROVED, "同意终止"),
        (ACTION_ABORT_REJECTED, "拒绝终止"),
        (ACTION_ABORTED_BY_CREATOR, "直接终止"),
        (ACTION_RESTARTED, "重启任务"),
        ("extension_requested", "申请延期"),
        ("extension_approved", "同意延期"),
        ("extension_rejected", "驳回延期"),
        ("intervention_requested", "申请领导介入"),
        ("intervention_continued", "支持继续"),
        ("intervention_abandoned", "支持终止"),
        (ACTION_COMPLETED_DIRECTLY, "直接完成"),
        (ACTION_WITHDRAWN, "撤回提交"),
        (ACTION_EXTENSION_WITHDRAWN, "撤回延期申请"),
        (ACTION_TASK_ARCHIVED, "归档任务"),
        (ACTION_TASK_UNARCHIVED, "取消归档"),
    ]
    # Processing records are append-only and may contain the former
    # completion_pending value. Keep that value readable without restoring it
    # as a live TaskItem stage.
    WORKFLOW_STAGE_HISTORY_CHOICES = [
        ("unassigned", "未分配"),
        ("pending_acceptance", "待接收"),
        ("not_started", "待开始"),
        (TaskItem.WORKFLOW_STAGE_PROCESSING, "进行中"),
        (TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION, "待确认"),
        ("leader_intervention", "领导介入"),
        ("completion_pending", "完成待确认（历史）"),
        (TaskItem.WORKFLOW_STAGE_COMPLETED, "已完成"),
        (TaskItem.WORKFLOW_STAGE_TERMINATED, "已终止"),
        ("archived", "已归档"),
    ]

    task = models.ForeignKey(
        TaskItem,
        related_name="process_records",
        on_delete=models.CASCADE,
    )
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    from_stage = models.CharField(max_length=32, choices=WORKFLOW_STAGE_HISTORY_CHOICES)
    to_stage = models.CharField(max_length=32, choices=WORKFLOW_STAGE_HISTORY_CHOICES)
    content_html = models.TextField(blank=True, default="")
    content_text = models.TextField(blank=True, default="")
    user_id = models.CharField(max_length=64, blank=True, default="")
    user_name = models.CharField(max_length=255, blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=255, blank=True, default="")
    # Snapshot of the receiving department represented at registration time.
    # NULL is legacy/unknown; new non-department records explicitly store "".
    # Do not infer this later from mutable membership, assignment or permissions.
    reporting_department_id = models.CharField(max_length=64, null=True, default=None, editable=False)
    task_version = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_process_records"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["task", "created_at"], name="idx_task_process_task_time"),
            models.Index(fields=["action"], name="idx_task_process_action"),
        ]


class TaskDeadlineExtension(models.Model):
    """A separate approval request; it never occupies the task's stage."""
    task = models.ForeignKey(TaskItem, related_name="deadline_extensions", on_delete=models.CASCADE)
    requested_date = models.DateField()
    original_date = models.DateField(null=True, blank=True)
    requested_by_user_id = models.CharField(max_length=64)
    requested_by_name = models.CharField(max_length=255, blank=True, default="")
    reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, default="pending", choices=[
        ("pending", "待确认"), ("approved", "已同意"), ("rejected", "已驳回"), ("cancelled", "已取消")])
    decided_by_user_id = models.CharField(max_length=64, blank=True, default="")
    decision_reason = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "task_deadline_extensions"
        constraints = [models.UniqueConstraint(fields=["task"], condition=models.Q(status="pending"),
            name="uniq_task_pending_extension")]


class TaskLeaderIntervention(models.Model):
    """A selected person's temporary read/decision grant for this task only."""
    task = models.ForeignKey(TaskItem, related_name="leader_interventions", on_delete=models.CASCADE)
    intervention_user_id = models.CharField(max_length=64)
    intervention_name = models.CharField(max_length=255, blank=True, default="")
    requested_by_user_id = models.CharField(max_length=64)
    requested_by_name = models.CharField(max_length=255, blank=True, default="")
    reason = models.TextField()
    from_stage = models.CharField(max_length=32)
    status = models.CharField(max_length=16, default="pending", choices=[
        ("pending", "待介入"), ("continued", "支持继续"), ("abandoned", "支持放弃"), ("cancelled", "已取消")])
    decision_reason = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "task_leader_interventions"
        constraints = [models.UniqueConstraint(fields=["task"], condition=models.Q(status="pending"),
            name="uniq_task_pending_intervention")]


class TaskHistoryLog(models.Model):
    """Append-only CRM-style operation history for tasks and categories.

    Target identifiers are snapshots rather than foreign keys so a later hard
    cleanup cannot erase the audit trail. ``node_id`` scopes structural task
    events to one occurrence of a shared task.
    """

    TARGET_TASK = "task"
    TARGET_CATEGORY = "category"
    TARGET_TYPE_CHOICES = [
        (TARGET_TASK, "任务"),
        (TARGET_CATEGORY, "标签"),
    ]

    target_type = models.CharField(max_length=16, choices=TARGET_TYPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    node_id = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=64)
    action_label = models.CharField(max_length=128, blank=True, default="")
    summary = models.TextField(blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_history_logs"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(target_type__in=["task", "category"]),
                name="valid_task_hist_target",
            ),
        ]
        indexes = [
            models.Index(
                fields=["target_type", "target_id", "-created_at"],
                name="idx_task_hist_target",
            ),
            models.Index(fields=["node_id", "-created_at"], name="idx_task_hist_node"),
        ]


class TaskTreeNode(models.Model):
    """One label/task occurrence; presentation never changes its identity."""

    DISPLAY_TASK = "task"
    DISPLAY_LABEL = "label"
    display_type = models.CharField(
        max_length=16,
        choices=[(DISPLAY_TASK, "任务"), (DISPLAY_LABEL, "标签")],
        default=DISPLAY_TASK,
    )
    # One-time migration/old link lookup, never a second source of structure.
    legacy_category_id = models.PositiveBigIntegerField(null=True, blank=True, unique=True)

    TREE_COMPANY = TaskItem.ORIGIN_COMPANY
    TREE_DEPARTMENT = TaskItem.ORIGIN_DEPARTMENT
    TREE_PERSON = TaskItem.ORIGIN_PERSON
    TREE_SCOPE_CHOICES = TaskItem.ORIGIN_CHOICES

    task = models.ForeignKey(
        TaskItem,
        related_name="tree_nodes",
        on_delete=models.CASCADE,
    )
    parent_node = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        related_name="child_nodes",
        on_delete=models.SET_NULL,
    )
    category = models.ForeignKey(
        TaskCategory,
        null=True,
        blank=True,
        related_name="task_nodes",
        on_delete=models.PROTECT,
    )
    tree_scope = models.CharField(
        max_length=16,
        choices=TREE_SCOPE_CHOICES,
        default=TREE_COMPANY,
    )
    tree_department = models.ForeignKey(
        TaskDepartment,
        null=True,
        blank=True,
        related_name="task_tree_nodes",
        on_delete=models.PROTECT,
    )
    tree_user_id = models.CharField(max_length=64, blank=True, default="")
    tree_view = models.ForeignKey(
        TaskUserView, null=True, blank=True, related_name="tree_nodes", on_delete=models.PROTECT,
    )
    sort_order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    is_deleted = models.BooleanField(default=False)
    created_by = models.CharField(max_length=64, blank=True, default="")
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        creating = self._state.adding
        result = super().save(*args, **kwargs)
        if creating:
            # All normal create/hard-copy paths establish provenance exactly
            # once. References and later moves cannot change it.
            values = dict(source_scope=self.tree_scope,
                source_department_id=self.tree_department_id,
                source_user_id=self.tree_user_id, source_view_id=self.tree_view_id,
                original_node_id=self.pk)
            if self.task.personal_work_owner_id:
                values.update(source_scope="person", source_department_id=None,
                    source_user_id=self.task.personal_work_owner_id, source_view_id=None)
            if TaskItem.objects.filter(pk=self.task_id, source_scope="").update(**values):
                for key, value in values.items():
                    setattr(self.task, key, value)
        return result

    class Meta:
        db_table = "task_tree_nodes"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["task", "is_deleted"], name="idx_task_node_task"),
            models.Index(fields=["parent_node", "is_deleted"], name="idx_task_node_parent"),
            models.Index(fields=["category", "is_deleted"], name="idx_task_node_category"),
            models.Index(
                fields=["tree_scope", "tree_department", "is_deleted"],
                name="idx_task_node_tree_dept",
            ),
            models.Index(
                fields=["tree_scope", "tree_user_id", "is_deleted"],
                name="idx_task_node_tree_user",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(display_type__in=["task", "label"]),
                name="valid_tree_node_display_type",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        tree_scope="company",
                        tree_department__isnull=True,
                        tree_user_id="",
                        tree_view__isnull=True,
                    )
                    | models.Q(
                        tree_scope="department",
                        tree_department__isnull=False,
                        tree_user_id="",
                        tree_view__isnull=True,
                    )
                    | (
                        models.Q(
                            tree_scope="person",
                            tree_department__isnull=True,
                        )
                        & ~models.Q(tree_user_id="")
                    )
                ),
                name="valid_task_tree_node_scope",
            ),
        ]


class TaskAssignee(models.Model):
    """An ordered employee assignment snapshot for a task."""

    task = models.ForeignKey(
        TaskItem,
        related_name="assignees",
        on_delete=models.CASCADE,
    )
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_assignees"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["task", "user_id"],
                name="uniq_task_assignee",
            ),
        ]
        indexes = [
            models.Index(fields=["user_id"], name="idx_task_assignee_user"),
        ]


class TaskParticipant(models.Model):
    """Shared task information; participation does not grant access."""

    task = models.ForeignKey(TaskItem, related_name="participants", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_participants"
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["task", "user_id"], name="uniq_task_participant")]


class TaskFollow(models.Model):
    """A private bookmark, never an ACL or notification subscription."""

    task = models.ForeignKey(TaskItem, related_name="follows", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_follows"
        constraints = [models.UniqueConstraint(fields=["task", "user_id"], name="uniq_task_follow")]


class TaskProcessReadState(models.Model):
    """Private high-water marks, shared by every occurrence of one task."""

    task = models.ForeignKey(TaskItem, related_name="process_read_states", on_delete=models.CASCADE)
    user_id = models.CharField(max_length=64)
    process_id = models.PositiveBigIntegerField(default=0)
    history_id = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_process_read_states"
        constraints = [models.UniqueConstraint(fields=["task", "user_id"], name="uniq_task_process_reader")]


class TaskAttachment(models.Model):
    task = models.ForeignKey(
        TaskItem,
        related_name="attachments",
        on_delete=models.CASCADE,
    )
    file = models.FileField(upload_to=task_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    uploaded_by_user_id = models.CharField(max_length=64)
    uploaded_by_name = models.CharField(max_length=255, blank=True, default="")
    uploaded_actor_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_attachments"
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["task", "created_at"], name="idx_task_attach_task_time"),
            models.Index(fields=["uploaded_by_user_id"], name="idx_task_attach_uploader"),
        ]


class TaskRecipient(models.Model):
    TYPE_DEPARTMENT = "department"
    TYPE_EMPLOYEE = "employee"
    TYPE_CHOICES = [
        (TYPE_DEPARTMENT, "部门"),
        (TYPE_EMPLOYEE, "人员"),
    ]

    task = models.ForeignKey(
        TaskItem,
        related_name="recipients",
        on_delete=models.CASCADE,
    )
    recipient_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    department = models.ForeignKey(
        TaskDepartment,
        null=True,
        blank=True,
        related_name="task_recipients",
        on_delete=models.SET_NULL,
    )
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_recipients"
        ordering = ["recipient_type", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["task", "recipient_type", "target_id"],
                name="uniq_task_recipient",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient_type", "target_id"], name="idx_task_recipient_target"),
            models.Index(fields=["department", "recipient_type"], name="idx_task_recipient_dept"),
        ]


class TaskRelation(models.Model):
    """An unordered link, independent of task content, workflow and tree positions.

    Retired links keep their version so a delayed unlink cannot remove a newer
    link between the same pair. Always store the smaller task ID on the left.
    """

    left_task = models.ForeignKey(TaskItem, on_delete=models.CASCADE, related_name="relations_as_left")
    right_task = models.ForeignKey(TaskItem, on_delete=models.CASCADE, related_name="relations_as_right")
    version = models.PositiveBigIntegerField(default=1)
    is_deleted = models.BooleanField(default=False)
    created_by_user_id = models.CharField(max_length=64)
    created_actor_user_id = models.CharField(max_length=64)
    updated_by_user_id = models.CharField(max_length=64)
    updated_actor_user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_relations"
        constraints = [
            models.UniqueConstraint(fields=["left_task", "right_task"], name="uniq_task_relation_pair"),
            models.CheckConstraint(condition=models.Q(left_task__lt=models.F("right_task")),
                                   name="ordered_task_relation_pair"),
        ]


class TaskDailyCollaborationEntry(models.Model):
    """Admission to a daily reminder board, never a task or plan position copy."""

    owner_user_id = models.CharField(max_length=64)
    business_date = models.DateField()
    task = models.ForeignKey(TaskItem, on_delete=models.CASCADE, related_name="daily_collaboration_entries")
    relationship = models.CharField(max_length=16, choices=[("incoming", "他人交办我的"), ("outgoing", "我交办他人的")])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_daily_collaboration_entries"
        constraints = [models.UniqueConstraint(fields=["owner_user_id", "business_date", "task", "relationship"],
            name="uniq_daily_collaboration_entry")]


class TaskDepartmentCollaborationEntry(models.Model):
    """Shared department reminder admission; never a task-tree position."""

    department = models.ForeignKey(TaskDepartment, on_delete=models.CASCADE)
    business_date = models.DateField()
    task = models.ForeignKey(TaskItem, on_delete=models.CASCADE)
    relationship = models.CharField(max_length=16, choices=[
        ("incoming", "公司交办部门的"), ("dept_incoming", "其他部门交办本部门的"),
        ("outgoing", "部门交办个人的"), ("dept_outgoing", "本部门交办给其他部门的")])
    progress_required = models.BooleanField(default=False)
    deadline_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_department_collaboration_entries"
        constraints = [models.UniqueConstraint(fields=["department", "business_date", "task", "relationship"],
            name="uniq_dept_collaboration_entry")]


from .archive_models import TaskArchiveAsset  # noqa: E402,F401
