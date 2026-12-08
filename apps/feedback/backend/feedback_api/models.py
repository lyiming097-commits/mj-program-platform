from pathlib import Path
import uuid

from django.db import models
from django.utils import timezone


def feedback_attachment_upload_to(_instance, filename: str) -> str:
    """Store uploaded videos under an opaque, date-partitioned path.

    The original filename is retained as metadata only.  Keeping the storage
    name opaque prevents user-controlled path components from reaching the
    filesystem and also avoids collisions between uploads with the same name.
    """
    suffix = Path(filename or "").suffix.lower()
    today = timezone.localdate()
    return f"feedback_attachments/{today:%Y/%m/%d}/{uuid.uuid4().hex}{suffix}"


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


class FeedbackCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "feedback_categories"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["sort_order", "id"], name="idx_feedback_category_sort"),
        ]


class FeedbackRecentSelection(models.Model):
    user_id = models.CharField(max_length=64)
    field = models.CharField(max_length=16, choices=[("category", "分类"), ("assignee", "负责人")])
    value = models.CharField(max_length=64)
    used_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "feedback_recent_selections"
        constraints = [
            models.UniqueConstraint(fields=["user_id", "field", "value"], name="uniq_feedback_recent_selection"),
        ]
        indexes = [
            models.Index(fields=["user_id", "field", "-used_at"], name="idx_feedback_recent_user"),
        ]


class FeedbackItem(models.Model):
    WORKFLOW_STAGE_REVIEW = "review"
    WORKFLOW_STAGE_PROCESSING = "processing"
    WORKFLOW_STAGE_COMPLETED = "completed"
    WORKFLOW_STAGE_ARCHIVED = "archived"
    WORKFLOW_STAGE_ABORTED = "aborted"
    WORKFLOW_STAGE_LEADER_INTERVENTION = "leader_intervention"
    WORKFLOW_STAGE_CHOICES = [
        (WORKFLOW_STAGE_REVIEW, "任务池"),
        (WORKFLOW_STAGE_PROCESSING, "处理中"),
        (WORKFLOW_STAGE_COMPLETED, "完成待确认"),
        (WORKFLOW_STAGE_ARCHIVED, "已完成"),
        (WORKFLOW_STAGE_LEADER_INTERVENTION, "领导介入"),
        (WORKFLOW_STAGE_ABORTED, "终止放弃"),
    ]
    WORKFLOW_STATE_PENDING_ABORT = "pending_abort"
    WORKFLOW_STATE_CHOICES = [
        *WORKFLOW_STAGE_CHOICES[:-2],
        (WORKFLOW_STATE_PENDING_ABORT, "放弃待确认"),
        WORKFLOW_STAGE_CHOICES[-2],
        WORKFLOW_STAGE_CHOICES[-1],
    ]
    WORKFLOW_STATUS_ACTIVE = "active"
    WORKFLOW_STATUS_ABORTED = WORKFLOW_STAGE_ABORTED
    WORKFLOW_STATUS_CHOICES = [
        (WORKFLOW_STATUS_ACTIVE, "进行中"),
        (WORKFLOW_STATUS_ABORTED, "终止放弃"),
    ]

    app_id = models.CharField(max_length=64, blank=True, default="")
    source_id = models.CharField(max_length=255, blank=True, default="")
    category = models.ForeignKey(
        FeedbackCategory,
        null=True,
        blank=True,
        related_name="feedback_items",
        on_delete=models.PROTECT,
    )
    title = models.CharField(max_length=200)
    detail_html = models.TextField()
    detail_text = models.TextField(blank=True, default="")
    is_processed = models.BooleanField(default=False)
    processing_result_html = models.TextField(blank=True, default="")
    assignee_user_id = models.CharField(max_length=64)
    assignee_name = models.CharField(max_length=128)
    assignee_avatar_url = models.TextField(blank=True, default="")
    executor_users = models.JSONField(default=list, blank=True)
    expected_completion_date = models.DateField(null=True, blank=True)
    estimated_completion_date = models.DateField(null=True, blank=True, editable=False)
    accepted_at = models.DateTimeField(null=True, blank=True, editable=False)
    workflow_stage = models.CharField(
        max_length=24,
        choices=WORKFLOW_STAGE_CHOICES,
        default=WORKFLOW_STAGE_REVIEW,
        db_index=True,
    )
    workflow_status = models.CharField(
        max_length=16,
        choices=WORKFLOW_STATUS_CHOICES,
        default=WORKFLOW_STATUS_ACTIVE,
        db_index=True,
    )
    workflow_status_reason = models.TextField(blank=True, default="")
    pending_abort_record = models.ForeignKey(
        "FeedbackProcessRecord",
        null=True,
        blank=True,
        related_name="+",
        on_delete=models.SET_NULL,
    )
    pending_abort_from_stage = models.CharField(max_length=24, blank=True, default="")
    intervention_user_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    intervention_name = models.CharField(max_length=128, blank=True, default="")
    intervention_request = models.ForeignKey(
        "FeedbackProcessRecord", null=True, blank=True, related_name="+", on_delete=models.SET_NULL,
    )
    creator_user_id = models.CharField(max_length=64)
    creator_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "feedback_items"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["deleted_at", "created_at"], name="idx_feedback_active_time"),
            models.Index(fields=["assignee_user_id", "deleted_at"], name="idx_feedback_assignee"),
            models.Index(fields=["creator_user_id", "deleted_at"], name="idx_feedback_creator"),
            models.Index(
                fields=["app_id", "deleted_at", "-created_at", "-id"],
                name="idx_feedback_app_latest",
            ),
            models.Index(
                fields=["app_id", "source_id", "deleted_at", "-created_at", "-id"],
                name="idx_feedback_source_latest",
            ),
            models.Index(
                fields=["workflow_status", "workflow_stage", "deleted_at"],
                name="idx_feedback_workflow",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(source_id="") | ~models.Q(app_id=""),
                name="chk_feedback_source_app",
            ),
        ]


class SoftwareSuggestionCounter(models.Model):
    app_id = models.CharField(max_length=64, primary_key=True)
    next_number = models.PositiveBigIntegerField(default=1)


class SoftwareSuggestion(models.Model):
    STATUS_DISCUSSION = "discussion"
    STATUS_DEFERRED = "deferred"
    app_id = models.CharField(max_length=64)
    number = models.PositiveBigIntegerField()
    title = models.CharField(max_length=200)
    detail = models.TextField()
    detail_html = models.TextField(blank=True, default="")
    # Retained for compatibility with stored suggestions; current APIs do not use categories.
    category = models.ForeignKey(FeedbackCategory, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="software_suggestions")
    activity_version = models.PositiveBigIntegerField(default=1)
    status = models.CharField(max_length=16, default=STATUS_DISCUSSION,
                              choices=[(STATUS_DISCUSSION, "待讨论"), (STATUS_DEFERRED, "暂缓")])
    creator_user_id = models.CharField(max_length=64)
    creator_name = models.CharField(max_length=128)
    revision = models.PositiveBigIntegerField(default=1)
    task = models.OneToOneField(FeedbackItem, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="software_suggestion")
    converted_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    deleted_by_name = models.CharField(max_length=128, blank=True, default="")
    deleted_actor_user_id = models.CharField(max_length=64, blank=True, default="")
    deleted_actor_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["app_id", "number"], name="uniq_suggestion_app_number")]
        indexes = [models.Index(fields=["app_id", "-number"], name="idx_suggestion_app_number"),
                   models.Index(fields=["app_id", "deleted_at", "-number"], name="idx_suggestion_active_number")]


class SoftwareSuggestionComment(models.Model):
    suggestion = models.ForeignKey(SoftwareSuggestion, on_delete=models.CASCADE, related_name="comments")
    content = models.TextField()
    content_html = models.TextField(blank=True, default="")
    creator_user_id = models.CharField(max_length=64)
    creator_name = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class SoftwareSuggestionFollow(models.Model):
    suggestion = models.ForeignKey(SoftwareSuggestion, on_delete=models.CASCADE, related_name="follows")
    user_id = models.CharField(max_length=64)
    read_version = models.PositiveBigIntegerField(default=0)
    task_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["suggestion", "user_id"], name="uniq_suggestion_follow_user")]
        indexes = [models.Index(fields=["user_id", "suggestion"], name="idx_suggestion_follow_user")]


class SoftwareSuggestionAttachment(models.Model):
    suggestion = models.ForeignKey(SoftwareSuggestion, on_delete=models.CASCADE, related_name="attachments")
    file = models.FileField(upload_to=feedback_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=128)
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=64)
    uploaded_actor_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["suggestion"], name="uniq_suggestion_video")]


class FeedbackFollow(models.Model):
    item = models.ForeignKey(
        FeedbackItem,
        related_name="follows",
        on_delete=models.CASCADE,
    )
    user_id = models.CharField(max_length=64)
    followed_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "feedback_follows"
        ordering = ["-followed_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["item", "user_id"],
                name="uniq_feedback_follow_item_user",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user_id", "read_at"],
                name="idx_fb_follow_user_read",
            ),
        ]


class FeedbackAttachment(models.Model):
    """A binary attachment belonging to a feedback item.

    At present the UI exposes the optional ``video`` type.  Keeping this as a
    separate model leaves room for additional attachment types without
    changing the feedback item row or embedding large binaries in JSON/HTML.
    """

    ATTACHMENT_TYPE_VIDEO = "video"
    ATTACHMENT_TYPE_CHOICES = [
        (ATTACHMENT_TYPE_VIDEO, "视频"),
    ]

    item = models.ForeignKey(
        FeedbackItem,
        related_name="attachments",
        on_delete=models.CASCADE,
    )
    attachment_type = models.CharField(
        max_length=16,
        choices=ATTACHMENT_TYPE_CHOICES,
        default=ATTACHMENT_TYPE_VIDEO,
    )
    file = models.FileField(upload_to=feedback_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=64)
    uploaded_actor_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "feedback_attachments"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["item", "attachment_type"],
                name="uniq_feedback_attachment_type",
            ),
        ]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_feedback_attachment_item"),
            models.Index(fields=["attachment_type"], name="idx_feedback_attachment_type"),
        ]


class FeedbackVideoUpload(models.Model):
    """Private, expiring upload; binding transfers file ownership to an attachment."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to=feedback_attachment_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    uploaded_by = models.CharField(max_length=64)
    uploaded_actor_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    attachment = models.ForeignKey(FeedbackAttachment, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        db_table = "feedback_video_uploads"


class FeedbackProcessRecord(models.Model):
    ACTION_CREATED = "created"
    ACTION_ACCEPTED = "accepted"
    ACTION_TRANSFERRED = "transferred"
    ACTION_PROGRESS = "progress"
    ACTION_COMPLETED = "completed"
    ACTION_RETURNED = "returned"
    ACTION_ARCHIVED = "archived"
    ACTION_ABORT_REQUESTED = "abort_requested"
    ACTION_ABORT_APPROVED = "abort_approved"
    ACTION_ABORT_REJECTED = "abort_rejected"
    ACTION_ABORTED_BY_CREATOR = "aborted_by_creator"
    ACTION_INTERVENTION_REQUESTED = "intervention_requested"
    ACTION_INTERVENTION_CONTINUED = "intervention_continued"
    ACTION_INTERVENTION_ABANDONED = "intervention_abandoned"
    ACTION_LEGACY_RESULT = "legacy_result"
    ACTION_LEGACY_TRANSITION = "legacy_transition"

    ACTION_CHOICES = [
        (ACTION_CREATED, "发起任务"),
        ("extension_requested", "申请延期"),
        ("extension_approved", "认可延期"),
        ("extension_rejected", "暂不认可延期"),
        (ACTION_ACCEPTED, "接受任务"),
        (ACTION_TRANSFERRED, "转交负责人"),
        (ACTION_PROGRESS, "登记处理"),
        (ACTION_COMPLETED, "提交办结"),
        (ACTION_RETURNED, "退回处理"),
        (ACTION_ARCHIVED, "确认归档"),
        (ACTION_ABORT_REQUESTED, "申请终止放弃"),
        (ACTION_ABORT_APPROVED, "同意终止"),
        (ACTION_ABORT_REJECTED, "拒绝终止"),
        (ACTION_ABORTED_BY_CREATOR, "终止放弃"),
        (ACTION_INTERVENTION_REQUESTED, "发起领导介入"),
        (ACTION_INTERVENTION_CONTINUED, "支持继续"),
        (ACTION_INTERVENTION_ABANDONED, "支持放弃"),
        (ACTION_LEGACY_RESULT, "历史处理记录"),
        (ACTION_LEGACY_TRANSITION, "历史状态变更"),
    ]

    item = models.ForeignKey(
        FeedbackItem,
        related_name="process_records",
        on_delete=models.CASCADE,
    )
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    from_stage = models.CharField(max_length=24, choices=FeedbackItem.WORKFLOW_STAGE_CHOICES)
    to_stage = models.CharField(max_length=24, choices=FeedbackItem.WORKFLOW_STAGE_CHOICES)
    content_html = models.TextField(blank=True, default="")
    content_text = models.TextField(blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    target_user_id = models.CharField(max_length=64, blank=True, default="")
    target_name = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "feedback_process_records"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_fb_process_item_time"),
            models.Index(fields=["action"], name="idx_fb_process_action"),
        ]


class FeedbackNotification(models.Model):
    """Durable, immutable event/recipient snapshots; survive task deletion."""

    event_key = models.CharField(max_length=160)
    item_id = models.PositiveBigIntegerField(null=True, blank=True)
    action = models.CharField(max_length=40)
    user_id = models.CharField(max_length=64)
    message_request_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    message = models.JSONField()
    status = models.CharField(max_length=16, default="pending")
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True, blank=True)
    lease_token = models.UUIDField(null=True, blank=True)
    result = models.JSONField(default=dict)
    error_code = models.CharField(max_length=100, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "feedback_notifications"
        constraints = [
            models.UniqueConstraint(fields=["event_key", "user_id"], name="uniq_feedback_notice_recipient"),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"], name="idx_feedback_notice_due"),
            models.Index(fields=["item_id", "created_at"], name="idx_feedback_notice_item"),
        ]


class FeedbackDeadlineExtension(models.Model):
    """A pending action attached to a task, independent of its workflow stage."""

    item = models.ForeignKey(FeedbackItem, related_name="deadline_extensions", on_delete=models.CASCADE)
    requested_date = models.DateField()
    original_date = models.DateField(null=True, blank=True)
    requested_by = models.CharField(max_length=64)
    status = models.CharField(max_length=16, default="pending", choices=[
        ("pending", "待认可"), ("approved", "已认可"), ("closed", "已结束"),
    ])
    revision = models.PositiveBigIntegerField(default=1)
    rejection_reason = models.TextField(blank=True, default="")
    decided_by = models.CharField(max_length=64, blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "feedback_deadline_extensions"
        constraints = [models.UniqueConstraint(fields=["item"], condition=models.Q(status="pending"),
                                               name="uniq_fb_pending_extension")]


class FeedbackReminderState(models.Model):
    item = models.OneToOneField(FeedbackItem, related_name="reminder_state", on_delete=models.CASCADE)
    review_started_at = models.DateTimeField(null=True, blank=True)
    review_first_on = models.DateField(null=True, blank=True)
    confirmation_started_at = models.DateTimeField(null=True, blank=True)
    intervention_started_at = models.DateTimeField(null=True, blank=True)
    overdue_deadline = models.DateField(null=True, blank=True)
    overdue_first_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "feedback_reminder_states"


class FeedbackReminderOperation(models.Model):
    request_id = models.UUIDField(primary_key=True)
    item = models.ForeignKey(FeedbackItem, on_delete=models.CASCADE)
    actor_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "feedback_reminder_operations"


class FeedbackReminderSchedule(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    last_run_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "feedback_reminder_schedule"


class FeedbackDailySummarySchedule(models.Model):
    """Singleton scheduler cursor; advances atomically with daily outbox rows."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    next_run_at = models.DateTimeField()
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_recipient_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "feedback_daily_summary_schedule"


class FeedbackHistory(models.Model):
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
        FeedbackItem,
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
        db_table = "feedback_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["item", "created_at"], name="idx_feedback_history_item"),
            models.Index(fields=["action"], name="idx_feedback_history_action"),
        ]
