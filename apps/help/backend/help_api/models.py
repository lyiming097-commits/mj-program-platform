from pathlib import Path
import uuid

from django.db import models
from django.utils import timezone


def help_attachment_upload_to(_instance, filename: str) -> str:
    """Store uploaded videos under an opaque, date-partitioned path.

    The original filename is retained as metadata only.  Keeping the storage
    name opaque prevents user-controlled path components from reaching the
    filesystem and also avoids collisions between uploads with the same name.
    """
    suffix = Path(filename or "").suffix.lower()
    today = timezone.localdate()
    return f"help_attachments/{today:%Y/%m/%d}/{uuid.uuid4().hex}{suffix}"


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    PERMISSION_USER = "user"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "管理员权限"),
        (PERMISSION_USER, "普通用户权限"),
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


class HelpCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "help_categories"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["sort_order", "id"], name="idx_help_category_sort"),
        ]


class HelpItem(models.Model):
    WORKFLOW_STAGE_REQUESTED = "requested"
    WORKFLOW_STAGE_HELPING = "helping"
    WORKFLOW_STAGE_RESOLUTION_PENDING = "resolution_pending"
    WORKFLOW_STAGE_RESOLVED = "resolved"
    WORKFLOW_STAGE_CANCELLED = "cancelled"
    WORKFLOW_STAGE_CHOICES = [
        (WORKFLOW_STAGE_REQUESTED, "求助池"),
        (WORKFLOW_STAGE_HELPING, "帮助中"),
        (WORKFLOW_STAGE_RESOLUTION_PENDING, "解决待确认"),
        (WORKFLOW_STAGE_RESOLVED, "已解决"),
        (WORKFLOW_STAGE_CANCELLED, "已取消"),
    ]
    WORKFLOW_STATE_CANCEL_PENDING = "cancel_pending"
    WORKFLOW_STATE_CHOICES = [
        *WORKFLOW_STAGE_CHOICES[:-1],
        (WORKFLOW_STATE_CANCEL_PENDING, "取消待确认"),
        WORKFLOW_STAGE_CHOICES[-1],
    ]

    category = models.ForeignKey(
        HelpCategory,
        null=True,
        blank=True,
        related_name="help_items",
        on_delete=models.PROTECT,
    )
    title = models.CharField(max_length=200)
    detail_html = models.TextField()
    detail_text = models.TextField(blank=True, default="")
    helper_user_id = models.CharField(max_length=64)
    helper_name = models.CharField(max_length=128)
    helper_avatar_url = models.TextField(blank=True, default="")
    collaborator_users = models.JSONField(default=list, blank=True)
    expected_resolution_date = models.DateField(null=True, blank=True)
    workflow_stage = models.CharField(
        max_length=32,
        choices=WORKFLOW_STAGE_CHOICES,
        default=WORKFLOW_STAGE_REQUESTED,
        db_index=True,
    )
    cancellation_reason = models.TextField(blank=True, default="")
    pending_cancel_record = models.ForeignKey(
        "HelpProcessRecord",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )
    pending_cancel_from_stage = models.CharField(max_length=32, blank=True, default="")
    requester_user_id = models.CharField(max_length=64)
    requester_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "help_items"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["deleted_at", "created_at"], name="idx_help_active_time"),
            models.Index(fields=["helper_user_id", "deleted_at"], name="idx_help_helper"),
            models.Index(fields=["requester_user_id", "deleted_at"], name="idx_help_requester"),
            models.Index(
                fields=["workflow_stage", "deleted_at"],
                name="idx_help_workflow",
            ),
        ]


class HelpAttachment(models.Model):
    """A binary attachment belonging to a help item.

    At present the UI exposes the optional ``video`` type.  Keeping this as a
    separate model leaves room for additional attachment types without
    changing the help item row or embedding large binaries in JSON/HTML.
    """

    ATTACHMENT_TYPE_VIDEO = "video"
    ATTACHMENT_TYPE_CHOICES = [
        (ATTACHMENT_TYPE_VIDEO, "视频"),
    ]

    item = models.ForeignKey(
        HelpItem,
        related_name="attachments",
        on_delete=models.CASCADE,
    )
    attachment_type = models.CharField(
        max_length=16,
        choices=ATTACHMENT_TYPE_CHOICES,
        default=ATTACHMENT_TYPE_VIDEO,
    )
    file = models.FileField(upload_to=help_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=64)
    uploaded_actor_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "help_attachments"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["item", "attachment_type"],
                name="uniq_help_attachment_type",
            ),
        ]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_help_attachment_item"),
            models.Index(fields=["attachment_type"], name="idx_help_attachment_type"),
        ]


class HelpProcessRecord(models.Model):
    ACTION_CREATED = "created"
    ACTION_ACCEPTED = "accepted"
    ACTION_TRANSFERRED = "transferred"
    ACTION_PROGRESS = "progress"
    ACTION_RESOLUTION_SUBMITTED = "resolution_submitted"
    ACTION_RETURNED = "returned"
    ACTION_RESOLUTION_CONFIRMED = "resolution_confirmed"
    ACTION_CANCEL_REQUESTED = "cancel_requested"
    ACTION_CANCEL_APPROVED = "cancel_approved"
    ACTION_CANCEL_REJECTED = "cancel_rejected"
    ACTION_CANCELLED_BY_REQUESTER = "cancelled_by_requester"

    ACTION_CHOICES = [
        (ACTION_CREATED, "发起求助"),
        (ACTION_ACCEPTED, "接受求助"),
        (ACTION_TRANSFERRED, "转交帮助负责人"),
        (ACTION_PROGRESS, "登记帮助"),
        (ACTION_RESOLUTION_SUBMITTED, "提交解决"),
        (ACTION_RETURNED, "退回继续帮助"),
        (ACTION_RESOLUTION_CONFIRMED, "确认解决"),
        (ACTION_CANCEL_REQUESTED, "申请取消"),
        (ACTION_CANCEL_APPROVED, "同意取消"),
        (ACTION_CANCEL_REJECTED, "拒绝取消"),
        (ACTION_CANCELLED_BY_REQUESTER, "取消求助"),
    ]

    item = models.ForeignKey(
        HelpItem,
        related_name="process_records",
        on_delete=models.CASCADE,
    )
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    from_stage = models.CharField(max_length=32, choices=HelpItem.WORKFLOW_STAGE_CHOICES)
    to_stage = models.CharField(max_length=32, choices=HelpItem.WORKFLOW_STAGE_CHOICES)
    content_html = models.TextField(blank=True, default="")
    content_text = models.TextField(blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "help_process_records"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_help_process_time"),
            models.Index(fields=["action"], name="idx_help_process_action"),
        ]


class HelpHistory(models.Model):
    ACTION_CREATE = "create"
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_RESTORE = "restore"

    ACTION_CHOICES = [
        (ACTION_CREATE, "新增"),
        (ACTION_UPDATE, "编辑"),
        (ACTION_DELETE, "删除"),
        (ACTION_RESTORE, "恢复"),
    ]

    item = models.ForeignKey(
        HelpItem,
        null=True,
        blank=True,
        related_name="history_entries",
        on_delete=models.SET_NULL,
    )
    item_title = models.CharField(max_length=200, blank=True, default="")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "help_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_help_history_item"),
            models.Index(fields=["action"], name="idx_help_history_action"),
        ]
