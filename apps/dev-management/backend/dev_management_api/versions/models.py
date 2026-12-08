from django.db import models

from ..requirements.models import DevelopmentRequirement
from ..shared.material_areas import MATERIAL_AREA_CHOICES


class VersionBranch(models.Model):
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SOURCE_CHOICES = (
        (PRODUCT_SOURCE_ARCHIVE, "产品档案"),
        (PRODUCT_SOURCE_CUSTOM, "自定义产品树"),
    )
    TYPE_MAIN = "main"
    TYPE_ITERATING = "iterating"
    TYPE_FROZEN = "frozen"
    TYPE_CHOICES = (
        (TYPE_MAIN, "主干"),
        (TYPE_ITERATING, "迭代分支"),
        (TYPE_FROZEN, "不迭代分支"),
    )
    material_area = models.CharField(max_length=16, choices=MATERIAL_AREA_CHOICES, default="production")

    STATUS_ACTIVE = "active"
    STATUS_INACTIVE = "inactive"
    STATUS_CHOICES = ((STATUS_ACTIVE, "有效"), (STATUS_INACTIVE, "已停用"))
    DEFAULT_MAIN_CHOICES = (
        ("structure", "结构图纸"),
        ("circuit", "电路图纸"),
        ("firmware", "固件程序"),
        ("schematic", "原理图"),
    )

    branch_no = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=255)
    branch_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default=TYPE_MAIN)
    default_main_kind = models.CharField(
        max_length=64, null=True, blank=True, editable=False,
    )
    parent_branch = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="child_branches",
        db_column="parent_branch_id",
    )
    base_version = models.ForeignKey(
        "VersionLog",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="based_branches",
        db_column="base_version_id",
    )
    product_source = models.CharField(
        max_length=16,
        choices=PRODUCT_SOURCE_CHOICES,
        default=PRODUCT_SOURCE_ARCHIVE,
    )
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_product = models.ForeignKey(
        "dev_management_api.CustomProductNode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="version_branches",
        db_column="custom_product_id",
    )
    product_domain_name = models.CharField(max_length=128, blank=True, default="")
    product_category_a_name = models.CharField(max_length=128, blank=True, default="")
    product_category_b_name = models.CharField(max_length=128, blank=True, default="")
    product_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_kingdee_code_snapshot = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_branches"
        ordering = ["name", "id"]
        indexes = [
            models.Index(fields=["parent_branch"], name="idx_dev_version_branch_parent"),
            models.Index(fields=["product_archive_id", "status"], name="idx_dev_ver_branch_product"),
            models.Index(fields=["product_source", "custom_product", "status"], name="idx_dev_ver_custom_product"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(material_area__in=("production", "development")), name="chk_dev_version_material_area"),
            models.UniqueConstraint(
                fields=["product_archive_id", "default_main_kind"],
                condition=models.Q(deleted_at__isnull=True),
                name="uniq_dev_default_main_kind",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(default_main_kind__isnull=True)
                    | models.Q(
                        product_source="archive",
                        branch_type="main",
                    )
                ),
                name="chk_dev_default_main_kind",
            ),
            models.UniqueConstraint(
                fields=["product_archive_id", "material_area", "name"],
                condition=models.Q(
                    branch_type="main",
                    status="active",
                    product_source="archive",
                    product_archive_id__isnull=False,
                    deleted_at__isnull=True,
                ),
                name="uniq_dev_active_main_product_name",
            ),
            models.UniqueConstraint(
                fields=["custom_product", "material_area", "name"],
                condition=models.Q(
                    branch_type="main",
                    status="active",
                    product_source="custom",
                    custom_product__isnull=False,
                    deleted_at__isnull=True,
                ),
                name="uniq_dev_active_main_custom_name",
            ),
            models.UniqueConstraint(
                fields=["base_version", "name"],
                condition=models.Q(
                    branch_type__in=("iterating", "frozen"),
                    status="active",
                    base_version__isnull=False,
                    deleted_at__isnull=True,
                ),
                name="uniq_dev_active_source_branch_name",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        branch_type="main",
                        parent_branch__isnull=True,
                        base_version__isnull=True,
                    )
                    | models.Q(
                        branch_type__in=("iterating", "frozen"),
                        parent_branch__isnull=False,
                        base_version__isnull=False,
                    )
                ),
                name="chk_dev_version_branch_shape",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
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
                name="chk_dev_version_product_source",
            ),
        ]


class MaterialDefinition(models.Model):
    """Global archive-product defaults. ACL lives in the existing policy relation."""
    key = models.CharField(max_length=64, primary_key=True)
    kind = models.CharField(max_length=16, choices=(("main", "默认主干"), ("collection", "默认资料夹")))
    name = models.CharField(max_length=255)
    material_area = models.CharField(max_length=16, choices=MATERIAL_AREA_CHOICES)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    revision = models.PositiveBigIntegerField(default=0)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_material_definitions"
        ordering = ["-material_area", "sort_order", "key"]
        constraints = [
            models.UniqueConstraint(fields=["material_area", "name"], condition=models.Q(deleted_at__isnull=True), name="uniq_dev_material_definition_name"),
            models.CheckConstraint(condition=models.Q(kind__in=("main", "collection")), name="chk_dev_material_definition_kind"),
            models.CheckConstraint(condition=models.Q(material_area__in=("production", "development")), name="chk_dev_material_definition_area"),
        ]


class VersionMainPermissionPolicy(models.Model):
    # Keep this public compatibility model and its table; it is the sole ACL source.
    main_kind = models.CharField(max_length=64, primary_key=True)
    readers = models.JSONField(default=list)
    writers = models.JSONField(default=list)
    revision = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_main_permission_policies"


class VersionMainPermissionManagement(models.Model):
    key = models.CharField(max_length=16, primary_key=True, default="default_mains", editable=False)
    managers = models.JSONField(default=list)
    revision = models.PositiveBigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_main_permission_management"
        constraints = [models.CheckConstraint(
            condition=models.Q(key="default_mains"), name="chk_dev_main_management_key",
        )]


class VersionLog(models.Model):
    TYPE_MAIN = "主干版本"
    TYPE_BRANCH = "分支版本"
    TYPE_CHOICES = ((TYPE_MAIN, TYPE_MAIN), (TYPE_BRANCH, TYPE_BRANCH))

    log_no = models.CharField(max_length=40, unique=True)
    branch = models.ForeignKey(VersionBranch, on_delete=models.PROTECT, related_name="logs")
    version_type = models.CharField(max_length=16, choices=TYPE_CHOICES)
    version_label = models.CharField(max_length=128)
    author_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    release_date = models.DateField(null=True, blank=True)
    customer_external_id = models.CharField(max_length=64, blank=True, default="")
    customer_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    initial_requirement = models.TextField(blank=True, default="")
    updates = models.TextField(blank=True, default="")
    verification_revision = models.PositiveIntegerField(default=0, editable=False)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_logs"
        ordering = ["-release_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["branch", "version_label"], name="uniq_dev_version_branch_label"),
        ]
        indexes = [
            models.Index(fields=["version_type", "release_date"], name="idx_dev_version_type_date"),
        ]


class VersionRequirement(models.Model):
    RELATION_CHOICES = (("包含", "包含"), ("初始需求", "初始需求"), ("修复", "修复"))

    version_log = models.ForeignKey(VersionLog, on_delete=models.CASCADE, related_name="requirement_links", db_column="version_log_id")
    requirement = models.ForeignKey(DevelopmentRequirement, null=True, blank=True, on_delete=models.RESTRICT, related_name="version_links")
    software_defect = models.ForeignKey("dev_management_api.SoftwareDefect", null=True, blank=True, on_delete=models.RESTRICT, related_name="version_links")
    relation_type = models.CharField(max_length=32, choices=RELATION_CHOICES, default="包含")
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_requirements"
        constraints = [
            models.UniqueConstraint(fields=["version_log", "requirement"], name="uniq_dev_version_requirement"),
            models.UniqueConstraint(fields=["version_log", "software_defect"], name="uniq_dev_version_soft_req"),
            models.CheckConstraint(condition=(models.Q(requirement__isnull=False, software_defect__isnull=True) | models.Q(requirement__isnull=True, software_defect__isnull=False)), name="chk_dev_version_req_kind"),
        ]
        indexes = [
            models.Index(fields=["requirement"], name="idx_dev_ver_req_req"),
        ]


class VersionVerification(models.Model):
    KIND_CHOICES = (("procurement", "采购核验"), ("production", "生产核验"), ("test", "测试核验"))

    version = models.ForeignKey(VersionLog, on_delete=models.CASCADE, related_name="verifications")
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    verified_by_user_id = models.CharField(max_length=64, blank=True, default="")
    verified_by_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_version_verifications"
        constraints = [
            models.UniqueConstraint(fields=["version", "kind"], name="uniq_dev_version_verification"),
            models.CheckConstraint(
                condition=models.Q(kind__in=("procurement", "production", "test")),
                name="chk_dev_version_verification_kind",
            ),
        ]


__all__ = ["MaterialDefinition", "VersionBranch", "VersionLog", "VersionRequirement", "VersionVerification", "VersionMainPermissionPolicy", "VersionMainPermissionManagement"]
