from django.db import models

from ..projects.models import ProjectStageOutput
from ..requirements.models import DevelopmentRequirement
from ..software_defects.models import SoftwareDefect
from ..tasks.models import ProjectTask
from ..versions.models import VersionLog
from ..shared.material_areas import MATERIAL_AREA_CHOICES


class Attachment(models.Model):
    attachment_no = models.CharField(max_length=40, unique=True)
    original_name = models.CharField(max_length=255)
    storage_key = models.CharField(max_length=512, unique=True)
    url = models.TextField(blank=True, default="")
    content_type = models.CharField(max_length=128, default="application/octet-stream")
    size_bytes = models.PositiveBigIntegerField(default=0)
    category = models.CharField(max_length=64, default="general")
    checksum = models.CharField(max_length=128, blank=True, default="")
    uploaded_by_user_id = models.CharField(max_length=64, blank=True, default="")
    uploaded_by_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(default=dict, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_attachments"
        ordering = ["-uploaded_at", "-id"]
        indexes = [
            models.Index(fields=["uploaded_by_user_id"], name="idx_dev_attachment_uploader"),
            models.Index(fields=["deleted_at"], name="idx_dev_attachment_deleted"),
        ]


class RequirementAttachment(models.Model):
    requirement = models.ForeignKey(DevelopmentRequirement, on_delete=models.CASCADE, related_name="attachment_links")
    attachment = models.ForeignKey(Attachment, on_delete=models.CASCADE, related_name="requirement_links")
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_requirement_attachments"
        constraints = [
            models.UniqueConstraint(fields=["requirement", "attachment"], name="uniq_dev_req_attachment"),
        ]
        indexes = [
            models.Index(fields=["requirement", "sort_order"], name="idx_dev_req_attachment_order"),
        ]


class SoftwareDefectAttachment(models.Model):
    software_defect = models.ForeignKey(
        SoftwareDefect,
        on_delete=models.CASCADE,
        related_name="attachment_links",
    )
    attachment = models.ForeignKey(
        Attachment,
        on_delete=models.CASCADE,
        related_name="software_defect_links",
    )
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_software_defect_attachments"
        constraints = [
            models.UniqueConstraint(
                fields=["software_defect", "attachment"],
                name="uniq_dev_defect_attachment",
            ),
        ]
        indexes = [
            models.Index(
                fields=["software_defect", "sort_order"],
                name="idx_dev_defect_attach_order",
            ),
        ]


class TaskAttachment(models.Model):
    task = models.ForeignKey(ProjectTask, on_delete=models.CASCADE, related_name="attachment_links")
    attachment = models.ForeignKey(Attachment, on_delete=models.CASCADE, related_name="task_links")
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_task_attachments"
        constraints = [
            models.UniqueConstraint(fields=["task", "attachment"], name="uniq_dev_task_attachment"),
        ]
        indexes = [
            models.Index(fields=["task", "sort_order"], name="idx_dev_task_attachment_order"),
        ]


class StageOutputAttachment(models.Model):
    stage_output = models.ForeignKey(ProjectStageOutput, on_delete=models.CASCADE, related_name="attachment_links", db_column="stage_output_id")
    attachment = models.ForeignKey(Attachment, on_delete=models.CASCADE, related_name="stage_output_links")
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_stage_output_attachments"
        constraints = [
            models.UniqueConstraint(fields=["stage_output", "attachment"], name="uniq_dev_output_attachment"),
        ]
        indexes = [
            models.Index(fields=["stage_output", "sort_order"], name="idx_dev_out_attach_order"),
        ]


class VersionAttachment(models.Model):
    version_log = models.ForeignKey(
        VersionLog,
        on_delete=models.CASCADE,
        related_name="attachment_links",
        db_column="version_log_id",
    )
    attachment = models.ForeignKey(
        Attachment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="version_links",
    )
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    original_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    content_type_snapshot = models.CharField(max_length=128, blank=True, default="application/octet-stream")
    size_bytes_snapshot = models.PositiveBigIntegerField(default=0)
    category_snapshot = models.CharField(max_length=64, blank=True, default="general")
    uploaded_at_snapshot = models.DateTimeField(null=True, blank=True)
    uploaded_by_user_id_snapshot = models.CharField(max_length=64, blank=True, default="")
    uploaded_by_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    retention_deleted_at = models.DateTimeField(null=True, blank=True)
    retention_purged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_attachments"
        constraints = [
            models.UniqueConstraint(fields=["version_log", "attachment"], name="uniq_dev_version_attachment"),
        ]
        indexes = [
            models.Index(fields=["version_log", "sort_order"], name="idx_dev_ver_attach_order"),
            models.Index(
                fields=["retention_deleted_at", "retention_purged_at"],
                name="idx_dev_ver_attach_cleanup",
            ),
        ]


class DevelopmentMaterialWorkspace(models.Model):
    """Independent document areas; one default area and named collections per product."""
    material_area = models.CharField(max_length=16, choices=MATERIAL_AREA_CHOICES, default="development")
    definition = models.ForeignKey("dev_management_api.MaterialDefinition", null=True, blank=True,
                                   on_delete=models.PROTECT, related_name="workspaces")
    product_key = models.CharField(max_length=80)
    kind = models.CharField(max_length=16, default="development", choices=(("development", "开发资料"), ("collection", "资料夹")))
    name = models.CharField(max_length=255, blank=True, default="")
    revision = models.PositiveBigIntegerField(default=0)
    sort_order = models.PositiveIntegerField(default=0)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_development_material_workspaces"
        constraints = [
            models.UniqueConstraint(fields=["product_key", "definition"], condition=models.Q(deleted_at__isnull=True), name="uniq_dev_workspace_definition"),
            models.UniqueConstraint(fields=["product_key"], condition=models.Q(kind="development"), name="uniq_dev_material_default_area"),
            models.UniqueConstraint(fields=["product_key", "material_area", "name"], condition=models.Q(deleted_at__isnull=True), name="uniq_dev_material_collection"),
            models.CheckConstraint(condition=models.Q(material_area__in=("production", "development")), name="chk_dev_workspace_area"),
            models.CheckConstraint(condition=~models.Q(kind="development") | models.Q(definition__isnull=False) | models.Q(material_area="development"), name="chk_dev_legacy_workspace_area"),
        ]


class DevelopmentMaterialFolder(models.Model):
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SOURCE_CHOICES = ((PRODUCT_SOURCE_ARCHIVE, "产品档案"), (PRODUCT_SOURCE_CUSTOM, "自定义产品"))

    workspace = models.ForeignKey(DevelopmentMaterialWorkspace, on_delete=models.CASCADE, related_name="folders")
    product_source = models.CharField(max_length=16, choices=PRODUCT_SOURCE_CHOICES)
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_product_id = models.PositiveBigIntegerField(null=True, blank=True)
    parent_folder = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    name = models.CharField(max_length=255)
    sort_order = models.IntegerField(default=0)
    revision = models.PositiveIntegerField(default=1)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_development_material_folders"
        ordering = ["sort_order", "name", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(product_source="archive", product_archive_id__isnull=False, custom_product_id__isnull=True)
                           | models.Q(product_source="custom", product_archive_id__isnull=True, custom_product_id__isnull=False)),
                name="dev_material_folder_product_scope",
            ),
            models.UniqueConstraint(fields=["workspace", "name"], condition=models.Q(deleted_at__isnull=True, parent_folder__isnull=True), name="uniq_dev_mat_workspace_root"),
            models.UniqueConstraint(fields=["parent_folder", "name"], condition=models.Q(deleted_at__isnull=True, parent_folder__isnull=False), name="uniq_dev_mat_child_name"),
        ]
        indexes = [
            models.Index(fields=["product_source", "product_archive_id", "custom_product_id", "deleted_at"], name="idx_dev_material_product"),
            models.Index(fields=["parent_folder", "sort_order"], name="idx_dev_material_parent_order"),
        ]


class DevelopmentMaterialAttachment(models.Model):
    workspace = models.ForeignKey(DevelopmentMaterialWorkspace, on_delete=models.CASCADE, related_name="files")
    folder = models.ForeignKey(DevelopmentMaterialFolder, null=True, blank=True, on_delete=models.CASCADE, related_name="attachment_links")
    name = models.CharField(max_length=255)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    attachment = models.ForeignKey(Attachment, on_delete=models.CASCADE, related_name="development_material_links")
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_development_material_attachments"
        constraints = [
            models.UniqueConstraint(fields=["workspace", "name"], condition=models.Q(folder__isnull=True), name="uniq_dev_material_root_file"),
            models.UniqueConstraint(fields=["folder", "name"], condition=models.Q(folder__isnull=False), name="uniq_dev_material_file_name"),
        ]
        indexes = [models.Index(fields=["folder", "sort_order"], name="idx_dev_material_attach_order")]


class DevelopmentMaterialOperation(models.Model):
    """Durable upload/directory receipts: retrying a lost response must not duplicate data."""
    workspace = models.ForeignKey(DevelopmentMaterialWorkspace, on_delete=models.CASCADE, related_name="operations")
    operation_id = models.CharField(max_length=80)
    actor_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_development_material_operations"
        constraints = [models.UniqueConstraint(fields=["workspace", "operation_id"], name="uniq_dev_material_operation")]


class MaterialUploadRecord(models.Model):
    """Successful uploads only. Snapshots survive content unlinking/retention."""
    operation_key = models.CharField(max_length=200, unique=True)
    product_source = models.CharField(max_length=16, choices=DevelopmentMaterialFolder.PRODUCT_SOURCE_CHOICES)
    product_id = models.PositiveBigIntegerField()
    material_area = models.CharField(max_length=16, choices=MATERIAL_AREA_CHOICES)
    workspace = models.ForeignKey(DevelopmentMaterialWorkspace, null=True, on_delete=models.SET_NULL, related_name="upload_records")
    branch = models.ForeignKey("dev_management_api.VersionBranch", null=True, on_delete=models.SET_NULL, related_name="upload_records")
    version = models.ForeignKey(VersionLog, null=True, on_delete=models.SET_NULL, related_name="upload_records")
    file_link = models.ForeignKey(DevelopmentMaterialAttachment, null=True, on_delete=models.SET_NULL, related_name="upload_records")
    attachment = models.ForeignKey(Attachment, null=True, on_delete=models.SET_NULL, related_name="material_upload_records")
    definition_id_snapshot = models.CharField(max_length=80, blank=True, default="")
    target_name = models.CharField(max_length=255)
    target_path = models.TextField()
    file_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=128)
    size_bytes = models.PositiveBigIntegerField()
    uploaded_by_user_id = models.CharField(max_length=64)
    uploaded_by_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    actor_user_id = models.CharField(max_length=64)
    actor_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    uploaded_at = models.DateTimeField()

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_material_upload_records"
        ordering = ["-uploaded_at", "-id"]
        indexes = [models.Index(fields=["product_source", "product_id", "-uploaded_at", "-id"], name="idx_dev_upload_product_time")]


__all__ = [
    "Attachment",
    "RequirementAttachment",
    "SoftwareDefectAttachment",
    "StageOutputAttachment",
    "TaskAttachment",
    "VersionAttachment",
    "DevelopmentMaterialFolder",
    "DevelopmentMaterialWorkspace",
    "DevelopmentMaterialAttachment",
    "DevelopmentMaterialOperation",
    "MaterialUploadRecord",
]
