from django.db import models

from ..requirements.development_periods import current_development_year
from ..requirements.lifecycle import ActiveRequirementManager


SOFTWARE_DEFECT_STAGES = (
    "未排期",
    "排期中",
    "待讨论",
    "开发中",
    "暂停",
    "已完成",
)
SOFTWARE_DEFECT_TYPES = (
    "产品优化",
    "新产品开发",
    "问题修复",
)


class SoftwareDefect(models.Model):
    objects = ActiveRequirementManager()
    all_objects = models.Manager()
    TYPE_PRODUCT_OPTIMIZATION = "产品优化"
    TYPE_NEW_PRODUCT_DEVELOPMENT = "新产品开发"
    TYPE_ISSUE_FIX = "问题修复"
    DEFECT_TYPE_CHOICES = tuple((value, value) for value in SOFTWARE_DEFECT_TYPES)

    SCOPE_CUSTOM_DOMAIN = "customDomain"
    SCOPE_CUSTOM_DIRECTORY = "customDirectory"
    SCOPE_CUSTOM_PRODUCT = "customProduct"
    SCOPE_PRODUCT_DOMAIN = "productDomain"
    SCOPE_CATEGORY_A = "categoryA"
    SCOPE_CATEGORY_B = "categoryB"
    SCOPE_PRODUCT = "product"
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SCOPE_CHOICES = (
        (SCOPE_PRODUCT_DOMAIN, "产品域"),
        (SCOPE_CATEGORY_A, "二级分类"),
        (SCOPE_CATEGORY_B, "产品分类"),
        (SCOPE_PRODUCT, "具体产品"),
        (SCOPE_CUSTOM_DOMAIN, "自定义产品域"),
        (SCOPE_CUSTOM_DIRECTORY, "自定义目录"),
        (SCOPE_CUSTOM_PRODUCT, "自定义产品"),
    )
    PRODUCT_SOURCE_CHOICES = (
        (PRODUCT_SOURCE_ARCHIVE, "产品档案"),
        (PRODUCT_SOURCE_CUSTOM, "自定义产品树"),
    )

    STAGE_UNSCHEDULED = "未排期"
    STAGE_SCHEDULED = "排期中"
    STAGE_DISCUSSION = "待讨论"
    STAGE_DEVELOPING = "开发中"
    STAGE_PAUSED = "暂停"
    STAGE_COMPLETED = "已完成"
    STAGE_CHOICES = tuple((value, value) for value in SOFTWARE_DEFECT_STAGES)
    PRIORITY_CHOICES = tuple((f"P{i}", f"P{i}") for i in range(4))
    DEVELOPMENT_MONTH_CHOICES = tuple((f"{month}月", f"{month}月") for month in range(1, 13))

    defect_no = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=255)
    customer_external_id = models.CharField(max_length=64, blank=True, default="")
    customer_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_source = models.CharField(max_length=16, choices=PRODUCT_SOURCE_CHOICES, default=PRODUCT_SOURCE_CUSTOM)
    product_scope_level = models.CharField(max_length=24, choices=PRODUCT_SCOPE_CHOICES)
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_scope_node = models.ForeignKey(
        "dev_management_api.CustomProductNode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="software_defects",
        db_column="custom_scope_node_id",
    )
    product_domain_name = models.CharField(max_length=128, blank=True, default="")
    product_category_a_name = models.CharField(max_length=128, blank=True, default="")
    product_category_b_name = models.CharField(max_length=128, blank=True, default="")
    product_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_kingdee_code_snapshot = models.CharField(max_length=128, blank=True, default="")
    defect_type = models.CharField(max_length=64, choices=DEFECT_TYPE_CHOICES)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    priority = models.CharField(max_length=8, choices=PRIORITY_CHOICES, blank=True, default="P2")
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default=STAGE_UNSCHEDULED)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    value_score = models.PositiveSmallIntegerField(null=True, blank=True)
    effort_score = models.PositiveSmallIntegerField(null=True, blank=True)
    risk_score = models.PositiveSmallIntegerField(null=True, blank=True)
    created_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    development_year = models.PositiveSmallIntegerField(null=True, blank=True, default=current_development_year)
    development_month = models.CharField(
        max_length=16,
        choices=DEVELOPMENT_MONTH_CHOICES,
        null=True,
        blank=True,
    )
    summary = models.TextField(blank=True, default="")
    acceptance_criteria = models.TextField(blank=True, default="")
    extension = models.JSONField(default=dict, blank=True)
    created_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_by_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by_user_id = models.CharField(max_length=64, blank=True, default="")
    transferred_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_software_defects"
        base_manager_name = "all_objects"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["stage"], name="idx_dev_defect_stage"),
            models.Index(fields=["priority"], name="idx_dev_defect_priority"),
            models.Index(fields=["owner_user_id"], name="idx_dev_defect_owner"),
            models.Index(fields=["custom_scope_node"], name="idx_dev_defect_scope"),
            models.Index(fields=["product_archive_id"], name="idx_dev_defect_archive"),
            models.Index(fields=["target_date"], name="idx_dev_defect_target"),
            models.Index(fields=["deleted_at"], name="idx_dev_defect_deleted"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(development_month__isnull=True)
                    | models.Q(development_month__in=tuple(f"{month}月" for month in range(1, 13)))
                ),
                name="chk_dev_defect_month",
            ),
            models.CheckConstraint(
                condition=models.Q(stage__in=SOFTWARE_DEFECT_STAGES),
                name="chk_dev_defect_stage",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True)
                    | models.Q(development_year__gte=2000, development_year__lte=9999)
                ),
                name="chk_dev_defect_year",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True, development_month__isnull=True)
                    | models.Q(development_year__isnull=False, development_month__isnull=False)
                ),
                name="chk_dev_defect_period_pair",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(product_source="custom", custom_scope_node__isnull=False, product_archive_id__isnull=True)
                    | models.Q(product_source="archive", custom_scope_node__isnull=True)
                ),
                name="chk_dev_defect_product_source",
            ),
        ]


__all__ = ["SoftwareDefect"]
