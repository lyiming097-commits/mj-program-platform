from django.db import models

from ..projects.models import DevelopmentProject, ProjectStage
from ..requirements.models import DevelopmentRequirement
from ..templates.models import ProjectTemplateTask


class ProjectTaskGroup(models.Model):
    project_stage = models.ForeignKey(ProjectStage, on_delete=models.CASCADE, related_name="task_groups")
    name = models.CharField(max_length=128)
    sort_order = models.PositiveIntegerField(default=0)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_task_groups"
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["project_stage", "name"], name="uniq_dev_task_group_name")]


class ProjectTask(models.Model):
    STATUS_CHOICES = (("未开始", "未开始"), ("进行中", "进行中"), ("完成", "完成"), ("提前完成", "提前完成"), ("延期完成", "延期完成"), ("待评审", "待评审"), ("阻塞", "阻塞"))
    RISK_CHOICES = (("正常", "正常"), ("关注", "关注"), ("风险", "风险"))

    task_no = models.CharField(max_length=40, unique=True)
    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="tasks")
    project_stage = models.ForeignKey(ProjectStage, on_delete=models.CASCADE, related_name="tasks", db_column="project_stage_id")
    template_task = models.ForeignKey(
        ProjectTemplateTask,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="project_tasks",
        db_column="template_task_id",
    )
    template_key = models.CharField(max_length=64, blank=True, default="")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    detail_content = models.TextField(blank=True, default="")
    is_fixed = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)
    task_group = models.ForeignKey(ProjectTaskGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    assignee_user_id = models.CharField(max_length=64, blank=True, default="")
    assignee_department_id = models.CharField(max_length=64, blank=True, default="")
    assignee_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="未开始")
    risk_level = models.CharField(max_length=16, choices=RISK_CHOICES, default="正常")
    progress_text = models.TextField(blank=True, default="")
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by_user_id = models.CharField(max_length=64, blank=True, default="")
    extension = models.JSONField(default=dict, blank=True)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_tasks"
        ordering = ["project_stage__sequence_no", "sort_order", "id"]
        indexes = [
            models.Index(fields=["project", "project_stage", "sort_order"], name="idx_dev_task_stage_order"),
            models.Index(fields=["project", "status"], name="idx_dev_task_status"),
            models.Index(fields=["assignee_user_id"], name="idx_dev_task_assignee_user"),
            models.Index(fields=["assignee_department_id"], name="idx_dev_task_assignee_dept"),
            models.Index(fields=["risk_level"], name="idx_dev_task_risk"),
            models.Index(fields=["due_date"], name="idx_dev_task_due_date"),
        ]


class TaskRequirement(models.Model):
    RELATION_CHOICES = (("实现", "实现"), ("验证", "验证"), ("依赖", "依赖"))

    task = models.ForeignKey(ProjectTask, on_delete=models.CASCADE, related_name="requirement_links")
    requirement = models.ForeignKey(DevelopmentRequirement, null=True, blank=True, on_delete=models.RESTRICT, related_name="task_links")
    software_defect = models.ForeignKey("dev_management_api.SoftwareDefect", null=True, blank=True, on_delete=models.RESTRICT, related_name="task_links")
    relation_type = models.CharField(max_length=32, choices=RELATION_CHOICES, default="实现")
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_task_requirements"
        constraints = [
            models.UniqueConstraint(fields=["task", "requirement"], name="uniq_dev_task_requirement"),
            models.UniqueConstraint(fields=["task", "software_defect"], name="uniq_dev_task_software_req"),
            models.CheckConstraint(condition=(models.Q(requirement__isnull=False, software_defect__isnull=True) | models.Q(requirement__isnull=True, software_defect__isnull=False)), name="chk_dev_task_req_kind"),
        ]
        indexes = [
            models.Index(fields=["requirement"], name="idx_dev_task_req_requirement"),
        ]


class TaskProviderSnapshot(models.Model):
    """Monotonic public projection; survives source task deletion."""

    source_task_id = models.PositiveBigIntegerField(primary_key=True)
    version = models.PositiveBigIntegerField(default=0)
    fingerprint = models.CharField(max_length=64, blank=True, default="")
    payload = models.JSONField(default=dict)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_task_provider_snapshots"


class TaskProviderGrant(models.Model):
    snapshot = models.ForeignKey(TaskProviderSnapshot, on_delete=models.CASCADE, related_name="grants")
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    version = models.PositiveBigIntegerField(default=0)
    capabilities = models.JSONField(default=dict)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_task_provider_grants"
        constraints = [models.UniqueConstraint(
            fields=["snapshot", "user_id", "actor_id"], name="uniq_dev_provider_subject",
        )]


class TaskProviderOperation(models.Model):
    operation_id = models.UUIDField(primary_key=True)
    source_task_id = models.PositiveBigIntegerField()
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    state = models.CharField(max_length=16, default="pending")
    code = models.CharField(max_length=64, blank=True, default="")
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_task_provider_operations"


__all__ = ["ProjectTask", "ProjectTaskGroup", "TaskRequirement", "TaskProviderSnapshot",
           "TaskProviderGrant", "TaskProviderOperation"]
