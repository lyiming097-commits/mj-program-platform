"""Independent presales tasks. Existing workflow-round schedules remain unchanged."""
from django.db import models
from .models import AuditedModel


class PresalesTask(AuditedModel):
    STATUS_CHOICES = [("not_started", "未开始"), ("in_progress", "进行中"), ("pending_review", "待审核"),
                      ("completed", "已完成"), ("paused", "已暂停"), ("cancelled", "已取消")]
    PRIORITY_CHOICES = [("critical", "重要且紧急"), ("urgent", "紧急"), ("normal", "一般"), ("low", "低")]
    CATEGORY_CHOICES = [(x, x) for x in ("概念方案", "效果图方案", "视觉方案", "施工图", "强弱电", "投标配合", "实施过程配合", "验收竣工", "需求调研", "空间设计", "技术方案", "渲染", "投标支持", "方案设计", "深化设计", "平面设计", "效果图", "设备方案", "工程预算", "设备预算", "投标", "项目申报", "技术支持", "维护", "其他")]
    URGENCY_CHOICES = [(x, x) for x in ("一般", "紧急", "非常紧急")]
    code = models.CharField(max_length=40, unique=True)
    project = models.ForeignKey("ServiceProject", on_delete=models.PROTECT, related_name="presales_tasks")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    node = models.ForeignKey("ProjectNode", null=True, blank=True, on_delete=models.PROTECT, related_name="independent_tasks")
    round_id = models.CharField(max_length=80, blank=True, default="")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default="其他")
    priority = models.CharField(max_length=16, choices=PRIORITY_CHOICES, default="normal")
    urgency = models.CharField(max_length=16, choices=URGENCY_CHOICES, default="一般")
    assignee_user_id = models.CharField(max_length=64)
    assignee_name = models.CharField(max_length=128)
    reviewer_user_id = models.CharField(max_length=64, blank=True, default="")
    reviewer_name = models.CharField(max_length=128, blank=True, default="")
    requires_review = models.BooleanField(default=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="not_started")
    review_status = models.CharField(max_length=20, default="not_submitted")
    planned_start_date = models.DateField(null=True, blank=True)
    planned_end_date = models.DateField(null=True, blank=True)
    actual_start_at = models.DateTimeField(null=True, blank=True)
    actual_end_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    current_review = models.ForeignKey("PresalesTaskReview", null=True, blank=True, on_delete=models.PROTECT, related_name="current_for_tasks")
    completion_snapshot = models.JSONField(default=dict, blank=True)
    revision = models.PositiveIntegerField(default=1)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "presales_tasks"
        ordering = ["-updated_at", "-id"]
        indexes = [models.Index(fields=["project", "status"], name="idx_pt_project_status"),
                   models.Index(fields=["assignee_user_id", "planned_start_date"], name="idx_pt_assignee_date"),
                   models.Index(fields=["reviewer_user_id", "status"], name="idx_pt_reviewer_status"),
                   models.Index(fields=["planned_end_date", "status"], name="idx_pt_due_status")]
        constraints = [models.CheckConstraint(condition=models.Q(planned_end_date__isnull=True) | models.Q(planned_start_date__isnull=True) | models.Q(planned_end_date__gte=models.F("planned_start_date")), name="pt_plan_date_order"),
                       models.CheckConstraint(condition=models.Q(actual_end_at__isnull=True) | models.Q(actual_start_at__isnull=True) | models.Q(actual_end_at__gte=models.F("actual_start_at")), name="pt_actual_date_order")]


class PresalesWorkLog(AuditedModel):
    task = models.ForeignKey(PresalesTask, on_delete=models.PROTECT, related_name="work_logs")
    contributor_user_id = models.CharField(max_length=64)
    contributor_name = models.CharField(max_length=128)
    work_date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    note = models.TextField(blank=True, default="")
    request_key = models.CharField(max_length=80)
    revision = models.PositiveIntegerField(default=1)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "presales_work_logs"
        ordering = ["-work_date", "-id"]
        indexes = [models.Index(fields=["contributor_user_id", "work_date"], name="idx_pwl_person_date")]
        constraints = [models.UniqueConstraint(fields=["task", "created_by", "request_key"], name="unique_pwl_request"),
                       models.CheckConstraint(condition=models.Q(hours__gt=0, hours__lte=24), name="pwl_hours_range")]


class PresalesTaskReview(AuditedModel):
    task = models.ForeignKey(PresalesTask, on_delete=models.PROTECT, related_name="reviews")
    attempt = models.PositiveIntegerField()
    submitted_by = models.CharField(max_length=64)
    submitted_name = models.CharField(max_length=128)
    submitted_at = models.DateTimeField()
    submitted_revision = models.PositiveIntegerField()
    snapshot = models.JSONField(default=dict)
    reviewer_user_id = models.CharField(max_length=64)
    reviewer_name = models.CharField(max_length=128)
    decided_by = models.CharField(max_length=64, blank=True, default="")
    decided_name = models.CharField(max_length=128, blank=True, default="")
    result = models.CharField(max_length=16, default="pending", choices=[("pending", "待审核"), ("approved", "通过"), ("rejected", "退回"), ("withdrawn", "已撤回")])
    opinion = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "presales_task_reviews"
        ordering = ["-attempt"]
        constraints = [models.UniqueConstraint(fields=["task", "attempt"], name="unique_ptr_attempt")]
