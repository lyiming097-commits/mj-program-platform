from django.db import models

from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..templates.models import ProjectLifecyclePeriod, ProjectTemplate, ProjectTemplateOutput


class DevelopmentProject(models.Model):
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SOURCE_CHOICES = (
        (PRODUCT_SOURCE_ARCHIVE, "产品档案"),
        (PRODUCT_SOURCE_CUSTOM, "自定义产品树"),
    )
    STATUS_CHOICES = (
        ("开发立项", "开发立项"),
        ("方案确认", "方案确认"),
        ("详细设计", "详细设计"),
        ("样机验证", "样机验证"),
        ("小批中试", "小批中试"),
        ("正式上市", "正式上市"),
        ("暂停", "暂停"),
        ("已完成", "已完成"),
    )
    RISK_CHOICES = (("正常", "正常"), ("关注", "关注"), ("风险", "风险"))

    project_no = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=255)
    project_type = models.CharField(max_length=64)
    template = models.ForeignKey(
        ProjectTemplate,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects",
        db_column="template_id",
    )
    template_revision = models.PositiveIntegerField(null=True, blank=True)
    customer_external_id = models.CharField(max_length=64, blank=True, default="")
    customer_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_source = models.CharField(
        max_length=16,
        choices=PRODUCT_SOURCE_CHOICES,
        null=True,
        blank=True,
        default=None,
    )
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_product = models.ForeignKey(
        "dev_management_api.CustomProductNode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="projects",
        db_column="custom_product_id",
    )
    product_domain_name = models.CharField(max_length=128, blank=True, default="")
    product_category_a_name = models.CharField(max_length=128, blank=True, default="")
    product_category_b_name = models.CharField(max_length=128, blank=True, default="")
    product_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_kingdee_code_snapshot = models.CharField(max_length=128, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="开发立项")
    current_stage = models.ForeignKey(
        "ProjectStage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="current_projects",
        db_column="current_stage_id",
    )
    progress = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    risk_level = models.CharField(max_length=16, choices=RISK_CHOICES, default="正常")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    summary = models.TextField(blank=True, default="")
    extension = models.JSONField(default=dict, blank=True)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_by_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_projects"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["status"], name="idx_dev_project_status"),
            models.Index(fields=["project_type"], name="idx_dev_project_type"),
            models.Index(fields=["owner_user_id"], name="idx_dev_project_owner"),
            models.Index(fields=["risk_level"], name="idx_dev_project_risk"),
            models.Index(fields=["due_date"], name="idx_dev_project_due_date"),
            models.Index(fields=["product_archive_id"], name="idx_dev_proj_archive_prod"),
            models.Index(fields=["product_source", "custom_product"], name="idx_dev_proj_custom_prod"),
            models.Index(
                fields=["product_domain_name", "product_category_a_name", "product_category_b_name"],
                name="idx_dev_proj_product_path",
            ),
            models.Index(fields=["deleted_at"], name="idx_dev_project_deleted"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(status="已归档"),
                name="chk_dev_proj_not_archived",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        product_source__isnull=True,
                        product_archive_id__isnull=True,
                        custom_product__isnull=True,
                    )
                    | models.Q(
                        product_source="archive",
                        product_archive_id__isnull=False,
                        custom_product__isnull=True,
                    )
                    | models.Q(
                        product_source="custom",
                        product_archive_id__isnull=True,
                        custom_product__isnull=False,
                    )
                ),
                name="chk_dev_proj_product_source",
            ),
        ]

    def save(self, *args, **kwargs):
        from django.db import transaction
        from .weekly_reports import synchronize_project
        inferred_source = False
        if not self.product_source:
            if self.product_archive_id is not None and self.custom_product_id is None:
                self.product_source = self.PRODUCT_SOURCE_ARCHIVE
                inferred_source = True
            elif self.custom_product_id is not None and self.product_archive_id is None:
                self.product_source = self.PRODUCT_SOURCE_CUSTOM
                inferred_source = True
        if inferred_source and kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"product_source"}
        # Capture both sides of a lifecycle/date change while holding its project
        # lock, including when the maintenance worker missed a week boundary.
        with transaction.atomic():
            if self.pk:
                previous = type(self).objects.select_for_update().filter(pk=self.pk).first()
                if previous:
                    synchronize_project(previous)
            super().save(*args, **kwargs)
            # update_fields may deliberately leave stale instance attributes
            # untouched; snapshot the persisted lifecycle/date values.
            synchronize_project(type(self).objects.get(pk=self.pk))
            if hasattr(self, "_current_weekly_reports"):
                del self._current_weekly_reports


class ProjectProduct(models.Model):
    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="product_links")
    product_source = models.CharField(max_length=16, choices=DevelopmentProject.PRODUCT_SOURCE_CHOICES)
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_product = models.ForeignKey(
        "dev_management_api.CustomProductNode", on_delete=models.PROTECT,
        null=True, blank=True, related_name="project_product_links",
    )
    product_domain_name = models.CharField(max_length=128, blank=True, default="")
    product_category_a_name = models.CharField(max_length=128, blank=True, default="")
    product_category_b_name = models.CharField(max_length=128, blank=True, default="")
    product_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_kingdee_code_snapshot = models.CharField(max_length=128, blank=True, default="")
    product_path_snapshot = models.JSONField(default=list, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_products"
        ordering = ["product_source", "product_archive_id", "custom_product_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["project", "product_archive_id"], name="uniq_dev_proj_prod_archive"),
            models.UniqueConstraint(fields=["project", "custom_product"], name="uniq_dev_proj_prod_custom"),
            models.CheckConstraint(
                condition=(
                    models.Q(product_source="archive", product_archive_id__isnull=False, custom_product__isnull=True)
                    | models.Q(product_source="custom", product_archive_id__isnull=True, custom_product__isnull=False)
                ), name="chk_dev_project_product_source",
            ),
        ]


class ProjectComment(models.Model):
    project = models.ForeignKey(DevelopmentProject, on_delete=models.PROTECT, related_name="comments")
    content = models.TextField()
    author_user_id = models.CharField(max_length=64)
    author_name_snapshot = models.CharField(max_length=128)
    author_actor_user_id = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_comments"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["project", "deleted_at", "created_at"], name="idx_dev_project_comments")]


class ProjectCommentAcceptance(models.Model):
    comment = models.ForeignKey(ProjectComment, on_delete=models.CASCADE, related_name="acceptances")
    acceptor_user_id = models.CharField(max_length=64)
    acceptor_name_snapshot = models.CharField(max_length=128)
    acceptor_actor_user_id = models.CharField(max_length=64)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_comment_acceptances"
        ordering = ["accepted_at", "id"]
        constraints = [models.UniqueConstraint(fields=["comment", "acceptor_user_id"], name="uniq_dev_project_comment_accept")]


class ProjectWeeklyReportPolicy(models.Model):
    """Activation boundary and maintenance cursor, independent of deployment time."""
    enabled_at = models.DateTimeField()
    synchronized_at = models.DateTimeField()

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_weekly_report_policy"


class ProjectWeeklyReport(models.Model):
    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="weekly_reports")
    week_start = models.DateField()
    required = models.BooleanField(default=False)
    eligibility_snapshot = models.JSONField(default=dict)
    content = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    submitted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    submitted_by_name = models.CharField(max_length=128, blank=True, default="")
    updated_by_name = models.CharField(max_length=128, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_weekly_reports"
        constraints = [models.UniqueConstraint(fields=["project", "week_start"], name="uniq_dev_project_weekly_report")]
        ordering = ["-week_start"]


class ProjectWeeklyReportAttachment(models.Model):
    report = models.ForeignKey(ProjectWeeklyReport, on_delete=models.CASCADE, related_name="attachment_links")
    attachment = models.ForeignKey("dev_management_api.Attachment", on_delete=models.PROTECT, related_name="weekly_report_links")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_weekly_report_attachments"
        constraints = [models.UniqueConstraint(fields=["report", "attachment"], name="uniq_dev_weekly_attachment")]


class ProjectWeeklyReportUpload(models.Model):
    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="weekly_report_uploads")
    week_start = models.DateField()
    session_id = models.UUIDField()
    subject_user_id = models.CharField(max_length=64)
    actor_user_id = models.CharField(max_length=64)
    attachment = models.OneToOneField("dev_management_api.Attachment", on_delete=models.CASCADE, related_name="weekly_report_upload")
    expires_at = models.DateTimeField()

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_weekly_report_uploads"


class ProjectParticipant(models.Model):
    project = models.ForeignKey(
        DevelopmentProject,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    user_id = models.CharField(max_length=64)
    user_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    added_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_participants"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "user_id"],
                name="uniq_dev_project_participant",
            ),
        ]
        indexes = [
            models.Index(fields=["user_id", "project"], name="idx_dev_participant_user"),
        ]


class ProjectRequirement(models.Model):
    RELATION_CHOICES = (("承接", "承接"), ("补充", "补充"), ("关联", "关联"))

    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="requirement_links")
    requirement = models.ForeignKey(DevelopmentRequirement, on_delete=models.RESTRICT, related_name="project_links")
    relation_type = models.CharField(max_length=32, choices=RELATION_CHOICES, default="承接")
    is_conversion = models.BooleanField(default=False)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_requirements"
        constraints = [
            models.UniqueConstraint(fields=["project", "requirement"], name="uniq_dev_project_requirement"),
        ]
        indexes = [
            models.Index(fields=["requirement"], name="idx_dev_proj_req_req"),
        ]


class ProjectSoftwareDefect(models.Model):
    RELATION_CHOICES = (("承接", "承接"), ("补充", "补充"), ("关联", "关联"))

    project = models.ForeignKey(
        DevelopmentProject,
        on_delete=models.CASCADE,
        related_name="software_defect_links",
    )
    software_defect = models.ForeignKey(
        SoftwareDefect,
        on_delete=models.RESTRICT,
        related_name="project_links",
    )
    relation_type = models.CharField(max_length=32, choices=RELATION_CHOICES, default="承接")
    is_conversion = models.BooleanField(default=False)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_software_defects"
        constraints = [
            models.UniqueConstraint(
                fields=["project", "software_defect"],
                name="uniq_dev_project_defect",
            ),
        ]
        indexes = [
            models.Index(fields=["software_defect"], name="idx_dev_proj_defect"),
        ]


class ProjectStage(models.Model):
    STATUS_CHOICES = (("未开始", "未开始"), ("进行中", "进行中"), ("已完成", "已完成"), ("暂停", "暂停"))
    GATE_CHOICES = (("未开始", "未开始"), ("进行中", "进行中"), ("通过", "通过"), ("不通过", "不通过"))

    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="stages")
    template_stage = models.ForeignKey(
        "dev_management_api.ProjectTemplateStage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="project_stages",
        db_column="template_stage_id",
    )
    stage_key = models.CharField(max_length=64)
    name = models.CharField(max_length=128)
    sequence_no = models.PositiveSmallIntegerField()
    lifecycle_period = models.CharField(
        max_length=24,
        choices=ProjectLifecyclePeriod.choices,
        default=ProjectLifecyclePeriod.EARLY,
    )
    estimated_days = models.PositiveIntegerField(default=14)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="未开始")
    gate_status = models.CharField(max_length=16, choices=GATE_CHOICES, default="未开始")
    gate_note = models.TextField(blank=True, default="")
    planned_start_date = models.DateField(null=True, blank=True)
    planned_due_date = models.DateField(null=True, blank=True)
    planned_due_manual = models.BooleanField(default=False)
    actual_start_date = models.DateField(null=True, blank=True)
    actual_end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_stages"
        ordering = ["sequence_no", "id"]
        constraints = [
            models.UniqueConstraint(fields=["project", "sequence_no"], name="uniq_dev_project_stage_order"),
            models.UniqueConstraint(fields=["project", "stage_key"], name="uniq_dev_project_stage_key"),
        ]
        indexes = [
            models.Index(fields=["project", "status"], name="idx_dev_project_stage_status"),
            models.Index(fields=["project", "gate_status"], name="idx_dev_project_stage_gate"),
        ]


class ProjectStageTransition(models.Model):
    ACTION_CHOICES = (("advance", "推进"), ("rollback", "回退"))

    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="stage_transitions")
    from_stage = models.ForeignKey(
        ProjectStage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outgoing_transitions",
    )
    to_stage = models.ForeignKey(
        ProjectStage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="incoming_transitions",
    )
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    reason = models.TextField(blank=True, default="")
    planned_date = models.DateField(null=True, blank=True)
    actual_date = models.DateField(null=True, blank=True)
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_stage_transitions"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["project", "created_at"], name="idx_dev_stage_trans_time"),
            models.Index(fields=["action"], name="idx_dev_stage_trans_action"),
        ]


class ProjectProgressLog(models.Model):
    project = models.ForeignKey(DevelopmentProject, on_delete=models.CASCADE, related_name="progress_logs")
    project_stage = models.ForeignKey(
        ProjectStage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="progress_logs",
        db_column="project_stage_id",
    )
    log_type = models.CharField(max_length=32, default="进展")
    title = models.CharField(max_length=255)
    content = models.TextField(blank=True, default="")
    actor_user_id = models.CharField(max_length=64, blank=True, default="")
    actor_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_progress_logs"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["project", "created_at"], name="idx_dev_progress_log_time"),
            models.Index(fields=["log_type"], name="idx_dev_progress_log_type"),
        ]


class ProjectStageOutput(models.Model):
    project_stage = models.ForeignKey(ProjectStage, on_delete=models.CASCADE, related_name="outputs", db_column="project_stage_id")
    template_output = models.ForeignKey(
        ProjectTemplateOutput,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="project_outputs",
        db_column="template_output_id",
    )
    output_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    sort_order = models.PositiveIntegerField(default=0)
    is_required = models.BooleanField(default=True)
    result_text = models.TextField(blank=True, default="")
    submitted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_stage_outputs"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["project_stage", "output_key"], name="uniq_dev_stage_output_key"),
        ]
        indexes = [
            models.Index(fields=["project_stage", "is_required"], name="idx_dev_stage_output_required"),
        ]


class ProjectStageOutputLink(models.Model):
    stage_output = models.ForeignKey(
        ProjectStageOutput,
        on_delete=models.CASCADE,
        related_name="links",
        db_column="stage_output_id",
    )
    name = models.CharField(max_length=255, blank=True, default="")
    url = models.URLField(max_length=2048)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_stage_output_links"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["stage_output", "url"],
                name="uniq_dev_stage_output_url",
            ),
        ]
        indexes = [
            models.Index(
                fields=["stage_output", "sort_order"],
                name="idx_dev_output_link_order",
            ),
        ]


__all__ = [
    "DevelopmentProject", "ProjectParticipant", "ProjectProgressLog", "ProjectRequirement",
    "ProjectSoftwareDefect", "ProjectStage",
    "ProjectStageOutput", "ProjectStageOutputLink", "ProjectStageTransition",
]
