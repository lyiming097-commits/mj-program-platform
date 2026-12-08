from django.db import models


class ProjectLifecyclePeriod(models.TextChoices):
    EARLY = "early", "前期"
    EARLY_MIDDLE = "early_middle", "前中期"
    MIDDLE = "middle", "中期"
    MIDDLE_LATE = "middle_late", "中后期"
    LATE = "late", "末期"


def lifecycle_period_for_sequence(sequence_no):
    try:
        sequence = int(sequence_no)
    except (TypeError, ValueError):
        sequence = 1
    return {
        1: ProjectLifecyclePeriod.EARLY,
        2: ProjectLifecyclePeriod.EARLY_MIDDLE,
        3: ProjectLifecyclePeriod.MIDDLE,
        4: ProjectLifecyclePeriod.MIDDLE_LATE,
    }.get(sequence, ProjectLifecyclePeriod.LATE)


class ProjectTemplate(models.Model):
    template_key = models.CharField(max_length=64, unique=True)
    project_type = models.CharField(max_length=64)
    revision = models.PositiveIntegerField(default=1)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_templates"
        ordering = ["project_type", "-revision", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project_type", "revision"],
                name="uniq_dev_template_revision",
            ),
        ]
        indexes = [
            models.Index(fields=["project_type", "is_active"], name="idx_dev_template_active"),
        ]


class ProjectTemplateStage(models.Model):
    template = models.ForeignKey(
        ProjectTemplate,
        on_delete=models.CASCADE,
        related_name="stages",
        db_column="template_id",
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
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_template_stages"
        ordering = ["sequence_no", "id"]
        constraints = [
            models.UniqueConstraint(fields=["template", "sequence_no"], name="uniq_dev_template_stage_order"),
            models.UniqueConstraint(fields=["template", "stage_key"], name="uniq_dev_template_stage_key"),
        ]


class ProjectTemplateTask(models.Model):
    template_stage = models.ForeignKey(
        ProjectTemplateStage,
        on_delete=models.CASCADE,
        related_name="tasks",
        db_column="template_stage_id",
    )
    task_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    is_fixed = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_template_tasks"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["template_stage", "task_key"], name="uniq_dev_template_task_key"),
        ]
        indexes = [
            models.Index(fields=["template_stage", "sort_order"], name="idx_dev_template_task_order"),
        ]


class ProjectTemplateOutput(models.Model):
    template_stage = models.ForeignKey(
        ProjectTemplateStage,
        on_delete=models.CASCADE,
        related_name="outputs",
        db_column="template_stage_id",
    )
    output_key = models.CharField(max_length=64)
    name = models.CharField(max_length=255)
    is_required = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_project_template_outputs"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["template_stage", "output_key"], name="uniq_dev_template_output_key"),
        ]
        indexes = [
            models.Index(fields=["template_stage", "sort_order"], name="idx_dev_template_output_order"),
        ]


__all__ = [
    "ProjectLifecyclePeriod", "ProjectTemplate", "ProjectTemplateOutput",
    "ProjectTemplateStage", "ProjectTemplateTask", "lifecycle_period_for_sequence",
]
