from django.db import models

from .development_periods import current_development_year
from .lifecycle import ActiveRequirementManager


class DevelopmentRequirement(models.Model):
    objects = ActiveRequirementManager()
    all_objects = models.Manager()
    TYPE_PRODUCT_OPTIMIZATION = "产品优化"
    TYPE_NEW_PRODUCT_DEVELOPMENT = "新产品开发"
    TYPE_ISSUE_FIX = "问题修复"
    REQUIREMENT_TYPE_CHOICES = (
        TYPE_PRODUCT_OPTIMIZATION,
        TYPE_NEW_PRODUCT_DEVELOPMENT,
        TYPE_ISSUE_FIX,
    )
    PRODUCT_SOURCE_ARCHIVE = "archive"
    PRODUCT_SOURCE_CUSTOM = "custom"
    PRODUCT_SOURCE_CHOICES = (
        (PRODUCT_SOURCE_ARCHIVE, "产品档案"),
        (PRODUCT_SOURCE_CUSTOM, "自定义产品树"),
    )
    SCOPE_PRODUCT_DOMAIN = "productDomain"
    SCOPE_CATEGORY_A = "categoryA"
    SCOPE_CATEGORY_B = "categoryB"
    SCOPE_LEVEL_FOUR = "levelFour"
    SCOPE_PRODUCT = "product"
    SCOPE_CUSTOM_DOMAIN = "customDomain"
    SCOPE_CUSTOM_DIRECTORY = "customDirectory"
    SCOPE_CUSTOM_PRODUCT = "customProduct"
    PRODUCT_SCOPE_CHOICES = (
        (SCOPE_PRODUCT_DOMAIN, "产品域"),
        (SCOPE_CATEGORY_A, "二级分类"),
        (SCOPE_CATEGORY_B, "产品分类"),
        (SCOPE_LEVEL_FOUR, "四级分类"),
        (SCOPE_PRODUCT, "具体产品"),
        (SCOPE_CUSTOM_DOMAIN, "自定义产品域"),
        (SCOPE_CUSTOM_DIRECTORY, "自定义目录"),
        (SCOPE_CUSTOM_PRODUCT, "自定义产品"),
    )
    STAGE_PENDING_REVIEW = "待审核"
    STAGE_UNSCHEDULED = "未排期"
    STAGE_DISCUSSION = "待讨论"
    STAGE_SCHEDULED = "排期中"
    STAGE_DEVELOPING = "开发中"
    STAGE_PAUSED = "暂停"
    STAGE_COMPLETED = "已完成"
    STAGE_REJECTED = "已驳回"
    STAGE_CHOICES = (
        (STAGE_PENDING_REVIEW, STAGE_PENDING_REVIEW),
        (STAGE_UNSCHEDULED, STAGE_UNSCHEDULED),
        (STAGE_DISCUSSION, STAGE_DISCUSSION),
        (STAGE_SCHEDULED, STAGE_SCHEDULED),
        (STAGE_DEVELOPING, STAGE_DEVELOPING),
        (STAGE_PAUSED, STAGE_PAUSED),
        (STAGE_COMPLETED, STAGE_COMPLETED),
        (STAGE_REJECTED, STAGE_REJECTED),
    )
    PRIORITY_CHOICES = tuple((f"P{i}", f"P{i}") for i in range(4))
    DEVELOPMENT_MONTH_CHOICES = tuple((f"{month}月", f"{month}月") for month in range(1, 13))

    requirement_no = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=255)
    customer_external_id = models.CharField(max_length=64, blank=True, default="")
    customer_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_source = models.CharField(
        max_length=16,
        choices=PRODUCT_SOURCE_CHOICES,
        default=PRODUCT_SOURCE_ARCHIVE,
    )
    product_scope_level = models.CharField(
        max_length=24,
        choices=PRODUCT_SCOPE_CHOICES,
        default=SCOPE_PRODUCT,
    )
    product_archive_id = models.PositiveBigIntegerField(null=True, blank=True)
    custom_scope_node = models.ForeignKey(
        "dev_management_api.CustomProductNode",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="requirements",
        db_column="custom_scope_node_id",
    )
    product_domain_name = models.CharField(max_length=128, blank=True, default="")
    product_category_a_name = models.CharField(max_length=128, blank=True, default="")
    product_category_b_name = models.CharField(max_length=128, blank=True, default="")
    product_level_four_name = models.CharField(max_length=128, blank=True, default="")
    product_name_snapshot = models.CharField(max_length=255, blank=True, default="")
    product_kingdee_code_snapshot = models.CharField(max_length=128, blank=True, default="")
    source = models.CharField(max_length=64, blank=True, default="")
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name_snapshot = models.CharField(max_length=128, blank=True, default="")
    priority = models.CharField(max_length=8, choices=PRIORITY_CHOICES, blank=True, default="P2")
    stage = models.CharField(max_length=32, choices=STAGE_CHOICES, default=STAGE_UNSCHEDULED)
    rejection_reason = models.TextField(blank=True, default="")
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    value_score = models.PositiveSmallIntegerField(null=True, blank=True)
    effort_score = models.PositiveSmallIntegerField(null=True, blank=True)
    risk_score = models.PositiveSmallIntegerField(null=True, blank=True)
    created_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    development_year = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        default=current_development_year,
    )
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
        db_table = "dev_requirements"
        base_manager_name = "all_objects"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["stage"], name="idx_dev_req_stage"),
            models.Index(fields=["priority"], name="idx_dev_req_priority"),
            models.Index(fields=["owner_user_id"], name="idx_dev_req_owner"),
            models.Index(fields=["product_archive_id"], name="idx_dev_req_archive_prod"),
            models.Index(fields=["product_source", "custom_scope_node"], name="idx_dev_req_custom_scope"),
            models.Index(
                fields=["product_domain_name", "product_category_a_name", "product_category_b_name"],
                name="idx_dev_req_product_path",
            ),
            models.Index(fields=["target_date"], name="idx_dev_req_target_date"),
            models.Index(fields=["deleted_at"], name="idx_dev_req_deleted"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(development_month__isnull=True)
                    | models.Q(development_month__in=tuple(f"{month}月" for month in range(1, 13)))
                ),
                name="chk_dev_req_month",
            ),
            models.CheckConstraint(
                condition=models.Q(stage__in=(
                    "待审核",
                    "未排期",
                    "待讨论",
                    "排期中",
                    "开发中",
                    "暂停",
                    "已完成",
                    "已驳回",
                )),
                name="chk_dev_req_stage",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True)
                    | models.Q(development_year__gte=2000, development_year__lte=9999)
                ),
                name="chk_dev_req_year",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(development_year__isnull=True, development_month__isnull=True)
                    | models.Q(development_year__isnull=False, development_month__isnull=False)
                ),
                name="chk_dev_req_period_pair",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(product_source="archive", custom_scope_node__isnull=True)
                    | models.Q(
                        product_source="custom",
                        product_archive_id__isnull=True,
                        custom_scope_node__isnull=False,
                    )
                ),
                name="chk_dev_req_product_source",
            ),
        ]


class RequirementIdentity(models.Model):
    hardware = models.OneToOneField(DevelopmentRequirement, null=True, blank=True, on_delete=models.PROTECT, related_name="logical_identity")
    software = models.OneToOneField("dev_management_api.SoftwareDefect", null=True, blank=True, on_delete=models.PROTECT, related_name="logical_identity")
    active_kind = models.CharField(max_length=8, choices=(("hardware", "硬件"), ("software", "软件")))
    revision = models.PositiveIntegerField(default=0)
    last_source_kind = models.CharField(max_length=8, blank=True, default="")
    last_signature = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_requirement_identities"
        constraints = [models.CheckConstraint(condition=(
            models.Q(active_kind="hardware", hardware__isnull=False)
            | models.Q(active_kind="software", software__isnull=False)
        ), name="chk_dev_req_identity_active")]


class RequirementOrigin(models.Model):
    ORIGIN_MAIJIE_MALL = "maijie-mall"
    ORIGIN_APP_CHOICES = ((ORIGIN_MAIJIE_MALL, ORIGIN_MAIJIE_MALL),)

    requirement = models.OneToOneField(
        DevelopmentRequirement,
        on_delete=models.CASCADE,
        related_name="origin",
    )
    origin_app = models.CharField(
        max_length=64,
        choices=ORIGIN_APP_CHOICES,
        default=ORIGIN_MAIJIE_MALL,
    )
    source_id = models.CharField(max_length=255)
    external_request_id = models.CharField(max_length=128)
    payload_fingerprint = models.CharField(max_length=64)
    preserved_review_result = models.CharField(max_length=16, null=True, blank=True)
    review_result_preserved = models.BooleanField(default=False)
    original_product_scope = models.JSONField(default=dict, blank=True)
    statistics_excluded_at = models.DateTimeField(null=True, blank=True)
    statistics_excluded_by_user_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "dev_management_api"
        db_table = "dev_requirement_origins"
        constraints = [
            models.UniqueConstraint(
                fields=["origin_app", "external_request_id"],
                name="uniq_dev_req_origin_request",
            ),
            models.CheckConstraint(
                condition=models.Q(origin_app="maijie-mall"),
                name="chk_dev_req_origin_app",
            ),
        ]
        indexes = [
            models.Index(
                fields=["origin_app", "source_id"],
                name="idx_dev_req_origin_source",
            ),
        ]


__all__ = ["DevelopmentRequirement", "RequirementOrigin", "RequirementIdentity"]
