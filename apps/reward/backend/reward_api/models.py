from pathlib import Path
import uuid

from django.db import models
from django.utils import timezone


def reward_attachment_upload_to(_instance, filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    today = timezone.localdate()
    return f"reward_attachments/{today:%Y/%m/%d}/{uuid.uuid4().hex}{suffix}"


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    PERMISSION_USER = "user"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [(PERMISSION_ADMIN, "管理员权限"), (PERMISSION_USER, "普通用户权限")]
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "成员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除成员"),
    ]

    permission = models.CharField(max_length=16, choices=PERMISSION_CHOICES)
    scope_type = models.CharField(max_length=24, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reward_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [models.UniqueConstraint(fields=["permission", "scope_type", "target_id"], name="uniq_reward_perm_rule")]
        indexes = [models.Index(fields=["permission", "scope_type"], name="idx_rw_perm_scope")]


class AppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reward_config_revisions"
        ordering = ["key"]


class RewardCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reward_categories"
        ordering = ["sort_order", "id"]
        indexes = [models.Index(fields=["sort_order", "id"], name="idx_rw_category_sort")]


class RewardApplication(models.Model):
    URGENCY_NORMAL = "normal"
    URGENCY_URGENT = "urgent"
    URGENCY_CHOICES = [(URGENCY_NORMAL, "一般"), (URGENCY_URGENT, "紧急")]
    STATE_APPROVAL = "approval"
    STATE_MATERIAL_REVISION = "material_revision"
    STATE_EXECUTION = "execution"
    STATE_CONFIRMATION = "confirmation"
    STATE_COMPLETED = "completed"
    STATE_REJECTED = "rejected"
    STATE_CHOICES = [
        (STATE_APPROVAL, "奖励审批中"),
        (STATE_MATERIAL_REVISION, "待补充材料"),
        (STATE_EXECUTION, "奖励执行中"),
        (STATE_CONFIRMATION, "奖励待确认"),
        (STATE_COMPLETED, "完成归档"),
        (STATE_REJECTED, "审批未通过"),
    ]

    category = models.ForeignKey(RewardCategory, null=True, blank=True, related_name="applications", on_delete=models.PROTECT)
    title = models.CharField(max_length=200)
    urgency = models.CharField(max_length=16, choices=URGENCY_CHOICES, default=URGENCY_NORMAL)
    reward_content_html = models.TextField(blank=True, default="")
    reward_content_text = models.TextField(blank=True, default="")
    application_note_html = models.TextField(blank=True, default="")
    application_note_text = models.TextField(blank=True, default="")

    creator_user_id = models.CharField(max_length=64)
    creator_name = models.CharField(max_length=128)
    recipient_user_id = models.CharField(max_length=64)
    recipient_name = models.CharField(max_length=128)
    recipient_avatar_url = models.TextField(blank=True, default="")
    recipient_department_id = models.CharField(max_length=64, blank=True, default="")
    recipient_department_name = models.CharField(max_length=128, blank=True, default="")
    executor_user_id = models.CharField(max_length=64)
    executor_name = models.CharField(max_length=128)
    executor_avatar_url = models.TextField(blank=True, default="")
    executor_department_id = models.CharField(max_length=64, blank=True, default="")
    executor_department_name = models.CharField(max_length=128, blank=True, default="")

    workflow_state = models.CharField(max_length=32, choices=STATE_CHOICES, default=STATE_APPROVAL, db_index=True)
    material_version = models.PositiveIntegerField(default=1)
    approval_round = models.PositiveIntegerField(default=1)
    execution_round = models.PositiveIntegerField(default=1)
    completed_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reward_applications"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["deleted_at", "-created_at"], name="idx_rw_active_time"),
            models.Index(fields=["workflow_state", "deleted_at"], name="idx_rw_state"),
            models.Index(fields=["creator_user_id", "deleted_at"], name="idx_rw_creator"),
            models.Index(fields=["recipient_user_id", "deleted_at"], name="idx_rw_recipient"),
            models.Index(fields=["executor_user_id", "deleted_at"], name="idx_rw_executor"),
        ]


class RewardApprovalTask(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_RETURNED = "returned"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "待审批"),
        (STATUS_APPROVED, "已通过"),
        (STATUS_RETURNED, "已退回"),
        (STATUS_REJECTED, "未通过"),
    ]
    SOURCE_INITIAL = "initial"
    SOURCE_APPROVER = "approver"
    SOURCE_EXECUTOR = "executor"
    SOURCE_CHOICES = [
        (SOURCE_INITIAL, "发起时指定"),
        (SOURCE_APPROVER, "审批人加签"),
        (SOURCE_EXECUTOR, "执行人补审"),
    ]

    application = models.ForeignKey(RewardApplication, related_name="approval_tasks", on_delete=models.CASCADE)
    approver_user_id = models.CharField(max_length=64)
    approver_name = models.CharField(max_length=128)
    approver_avatar_url = models.TextField(blank=True, default="")
    approver_department_id = models.CharField(max_length=64, blank=True, default="")
    approver_department_name = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES, default=SOURCE_INITIAL)
    added_by_user_id = models.CharField(max_length=64, blank=True, default="")
    added_by_name = models.CharField(max_length=128, blank=True, default="")
    decision_actor_user_id = models.CharField(max_length=64, blank=True, default="")
    decision_actor_name = models.CharField(max_length=128, blank=True, default="")
    approved_material_version = models.PositiveIntegerField(null=True, blank=True)
    approved_round = models.PositiveIntegerField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reward_approval_tasks"
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["application", "approver_user_id"], name="uniq_rw_approval_user")]
        indexes = [
            models.Index(fields=["application", "status"], name="idx_rw_approval_state"),
            models.Index(fields=["approver_user_id", "status"], name="idx_rw_approver_todo"),
        ]


class RewardMaterialRevision(models.Model):
    application = models.ForeignKey(RewardApplication, related_name="material_revisions", on_delete=models.CASCADE)
    version = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    category_id_snapshot = models.BigIntegerField(null=True, blank=True)
    category_name = models.CharField(max_length=80, blank=True, default="")
    urgency = models.CharField(max_length=16, choices=RewardApplication.URGENCY_CHOICES)
    reward_content_html = models.TextField(blank=True, default="")
    reward_content_text = models.TextField(blank=True, default="")
    application_note_html = models.TextField(blank=True, default="")
    application_note_text = models.TextField(blank=True, default="")
    video_metadata = models.JSONField(default=dict, blank=True)
    attachments = models.ManyToManyField("RewardAttachment", related_name="material_revisions", blank=True)
    submitted_by_user_id = models.CharField(max_length=64)
    submitted_by_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reward_material_revisions"
        ordering = ["-version", "-id"]
        constraints = [models.UniqueConstraint(fields=["application", "version"], name="uniq_rw_material_version")]


class RewardProcessRecord(models.Model):
    ACTION_CREATED = "created"
    ACTION_APPROVED = "approved"
    ACTION_APPROVED_AND_ADDED = "approved_and_added"
    ACTION_MATERIALS_RETURNED = "materials_returned"
    ACTION_MATERIALS_RESUBMITTED = "materials_resubmitted"
    ACTION_APPROVAL_REJECTED = "approval_rejected"
    ACTION_EXECUTION_APPROVAL_ADDED = "execution_approval_added"
    ACTION_EXECUTOR_TRANSFERRED = "executor_transferred"
    ACTION_EXECUTION_COMPLETED = "execution_completed"
    ACTION_IMPLEMENTATION_CONFIRMED = "implementation_confirmed"
    ACTION_EXECUTION_RETURNED = "execution_returned"
    ACTION_CHOICES = [
        (ACTION_CREATED, "提交材料"),
        (ACTION_APPROVED, "审批通过"),
        (ACTION_APPROVED_AND_ADDED, "审批通过并加签"),
        (ACTION_MATERIALS_RETURNED, "退回补充材料"),
        (ACTION_MATERIALS_RESUBMITTED, "重新提交材料"),
        (ACTION_APPROVAL_REJECTED, "审批不通过"),
        (ACTION_EXECUTION_APPROVAL_ADDED, "增加补充审批"),
        (ACTION_EXECUTOR_TRANSFERRED, "转交执行"),
        (ACTION_EXECUTION_COMPLETED, "执行完成"),
        (ACTION_IMPLEMENTATION_CONFIRMED, "确认奖励落实"),
        (ACTION_EXECUTION_RETURNED, "退回重新执行"),
    ]
    application = models.ForeignKey(RewardApplication, related_name="process_records", on_delete=models.CASCADE)
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    from_state = models.CharField(max_length=32, choices=RewardApplication.STATE_CHOICES)
    to_state = models.CharField(max_length=32, choices=RewardApplication.STATE_CHOICES)
    material_version = models.PositiveIntegerField(default=1)
    approval_round = models.PositiveIntegerField(default=1)
    execution_round = models.PositiveIntegerField(default=1)
    content_html = models.TextField(blank=True, default="")
    content_text = models.TextField(blank=True, default="")
    data = models.JSONField(default=dict, blank=True)
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reward_process_records"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["application", "-created_at"], name="idx_rw_process_time"),
            models.Index(fields=["actor_user_id"], name="idx_rw_process_actor"),
        ]


class RewardAttachment(models.Model):
    ATTACHMENT_TYPE_FILE = "file"
    ATTACHMENT_TYPE_VIDEO = "video"
    ATTACHMENT_TYPE_CHOICES = [
        (ATTACHMENT_TYPE_FILE, "文件"),
        (ATTACHMENT_TYPE_VIDEO, "视频"),
    ]
    application = models.ForeignKey(RewardApplication, related_name="attachments", on_delete=models.CASCADE)
    attachment_type = models.CharField(max_length=16, choices=ATTACHMENT_TYPE_CHOICES, default=ATTACHMENT_TYPE_VIDEO)
    file = models.FileField(upload_to=reward_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=128, blank=True, default="")
    uploaded_actor_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reward_attachments"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["application", "attachment_type"], name="idx_rw_attach_app_type")]


class RewardHistory(models.Model):
    ACTION_CREATE = "create"
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_RESTORE = "restore"
    ACTION_CHOICES = [(ACTION_CREATE, "新增"), (ACTION_UPDATE, "编辑"), (ACTION_DELETE, "删除"), (ACTION_RESTORE, "恢复")]
    application = models.ForeignKey(RewardApplication, null=True, blank=True, related_name="history_entries", on_delete=models.SET_NULL)
    application_title = models.CharField(max_length=200, blank=True, default="")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reward_history"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["application", "-created_at"], name="idx_rw_history_time")]
