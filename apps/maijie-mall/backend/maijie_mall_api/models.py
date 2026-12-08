import uuid

from django.db import models


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Department(TimestampedModel):
    dept_id = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    sort_order = models.IntegerField(default=0)
    status = models.CharField(max_length=20, default="active")


class AppUser(TimestampedModel):
    auth_user_id = models.CharField(max_length=128, unique=True, db_index=True)
    name = models.CharField(max_length=80)
    avatar_url = models.URLField(max_length=500, blank=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, default="active")
    can_use_system_admin = models.BooleanField(default=False)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    department_ids = models.JSONField(default=list, blank=True)
    department_ancestor_ids = models.JSONField(default=list, blank=True)
    org_revision = models.BigIntegerField(null=True, blank=True)
    org_synced_at = models.DateTimeField(null=True, blank=True)


class MallPricePreference(TimestampedModel):
    PRICE_MARKET_REFERENCE = "market_reference"
    PRICE_BUDGET = "budget"
    PRICE_DEALER = "dealer"
    PRICE_SALESPERSON = "salesperson"
    PRICE_A1 = "a1"
    PRICE_TYPE_CHOICES = [
        (PRICE_MARKET_REFERENCE, "媒体价格"),
        (PRICE_BUDGET, "预算价"),
        (PRICE_DEALER, "经销商价"),
        (PRICE_SALESPERSON, "业务员推荐出厂价"),
        (PRICE_A1, "A1价格"),
    ]

    user = models.OneToOneField(
        AppUser,
        on_delete=models.CASCADE,
        related_name="mall_price_preference",
    )
    price_type = models.CharField(
        max_length=32,
        choices=PRICE_TYPE_CHOICES,
        default=PRICE_MARKET_REFERENCE,
    )
    market_reference_adjustment = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    budget_adjustment = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    dealer_adjustment = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    salesperson_adjustment = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    a1_adjustment = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    display_duration_minutes = models.PositiveIntegerField(default=10)
    display_durations_minutes = models.JSONField(default=dict, blank=True)
    display_expires_at = models.DateTimeField(null=True, blank=True)


class MallPriceAccessSetting(TimestampedModel):
    key = models.CharField(max_length=32, primary_key=True, default="default")
    password_hash = models.CharField(max_length=256, blank=True)
    encrypted_password = models.TextField(blank=True)


class Permission(models.Model):
    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=20)
    resource = models.CharField(max_length=100, blank=True)
    action = models.CharField(max_length=50, blank=True)
    field_key = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=240, blank=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    sort_order = models.IntegerField(default=0)


class Role(TimestampedModel):
    name = models.CharField(max_length=50)
    code = models.CharField(max_length=50, unique=True)
    description = models.CharField(max_length=240, blank=True)
    status = models.CharField(max_length=20, default="active")
    permissions = models.ManyToManyField(Permission, blank=True, related_name="roles")
    users = models.ManyToManyField(AppUser, blank=True, related_name="roles")


class RoleAssignmentConfig(models.Model):
    key = models.CharField(max_length=32, primary_key=True, default="default")
    revision = models.PositiveBigIntegerField(default=0)
    configured = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)


class RoleAssignmentRule(models.Model):
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "人员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除人员"),
    ]

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="assignment_rules")
    scope_type = models.CharField(max_length=24, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=128)
    target_name = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["role_id", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["role", "scope_type", "target_id"],
                name="uniq_mall_role_assignment_rule",
            ),
        ]


class Category(TimestampedModel):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    introduction_video_url = models.TextField(blank=True, default="")
    introduction_videos = models.JSONField(default=list, blank=True)
    introduction_files = models.JSONField(default=list, blank=True)
    # ``sort_order`` mirrors the product archive. Second- and third-level
    # archive nodes also reset ``display_order`` on sync, while local nodes
    # retain decimal ranks so they can sit between two archive categories.
    sort_order = models.IntegerField(default=0)
    source_sort_order = models.IntegerField(null=True, blank=True)
    display_order = models.DecimalField(max_digits=20, decimal_places=6, default=0)
    source_origin = models.CharField(max_length=20, default="local")
    status = models.CharField(max_length=20, default="active")
    # Optional mall-owned visibility override. Archive sync may reactivate a
    # taxonomy node that was merely absent from a source snapshot, but must
    # never undo an explicit enable/disable choice made in mall settings.
    mall_status_override = models.CharField(max_length=20, blank=True, default="")
    icon = models.CharField(max_length=200, blank=True)
    description = models.CharField(max_length=500, blank=True)


class MallCategoryRecommendation(TimestampedModel):
    category = models.OneToOneField(Category, on_delete=models.CASCADE, related_name="recommendation")
    primary_brand = models.CharField(max_length=100, blank=True)
    secondary_brand = models.CharField(max_length=100, blank=True)
    revision = models.PositiveIntegerField(default=0)


class ProductCatalog(TimestampedModel):
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=100, unique=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    catalog_kind = models.CharField(max_length=30, default="formal")
    product_scope = models.CharField(max_length=30, blank=True)
    product_owner = models.CharField(max_length=50, blank=True)
    product_type = models.CharField(max_length=30, blank=True)
    route_path = models.CharField(max_length=200, blank=True)
    route_query = models.TextField(blank=True)
    sort_order = models.IntegerField(default=0)
    status = models.CharField(max_length=20, default="active")
    description = models.CharField(max_length=500, blank=True)


class Product(TimestampedModel):
    product_archive_id = models.BigIntegerField(null=True, blank=True, unique=True)
    archive_updated_at = models.DateTimeField(null=True, blank=True)
    archive_synced_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # Snapshot of the product-archive commodity binding. Keeping this local
    # makes mall listing/detail reads independent of a remote archive request.
    commodity_info = models.JSONField(null=True, blank=True)
    # Mall-only presentation preference, deliberately excluded from archive sync.
    card_cover_slot = models.CharField(max_length=64, null=True, blank=True)
    sku = models.CharField(max_length=100, unique=True, null=True, blank=True)
    name = models.CharField(max_length=200, db_index=True)
    full_name = models.CharField(max_length=255, blank=True, db_index=True)
    kingdee_code = models.CharField(max_length=128, blank=True, db_index=True)
    lifecycle = models.CharField(max_length=64, blank=True)
    packaging_method = models.TextField(blank=True)
    configuration_info = models.TextField(blank=True)
    # Product-archive service charges are single-unit values.  They are
    # synchronized into the mall so product-sales rows can opt in per line
    # without changing historical snapshots when the archive price changes.
    has_installation_fee = models.BooleanField(default=False)
    installation_fee = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    has_debugging_fee = models.BooleanField(default=False)
    debugging_fee = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    mall_catalog = models.ForeignKey(ProductCatalog, null=True, blank=True, on_delete=models.SET_NULL, related_name="products")
    brand = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    usage_guide = models.TextField(blank=True)
    specs = models.TextField(blank=True)
    unit = models.CharField(max_length=20, default="个")
    guide_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    a1_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    a0_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    bom_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salesperson_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    dealer_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    budget_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    market_reference_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    supplier = models.CharField(max_length=200, blank=True)
    purchase_cycle = models.CharField(max_length=50, blank=True)
    internal_remark = models.TextField(blank=True)
    customization_config = models.JSONField(null=True, blank=True)
    archive_parameters = models.JSONField(default=list, blank=True)
    tags = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=20, default="draft", db_index=True)
    sort_order = models.IntegerField(default=0)
    # Discount products are local mall products.  An imported retired archive
    # product is copied into this row and never keeps the archive source id,
    # so later archive syncs cannot overwrite the editable discount copy.
    is_discount = models.BooleanField(default=False, db_index=True)
    discount_origin_product = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="discount_copies",
    )
    # Custom products follow the same local-only lifecycle as discount
    # products, but remain a distinct storefront and administration type.
    is_custom_product = models.BooleanField(default=False, db_index=True)
    custom_origin_product = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="custom_copies",
    )
    is_deleted = models.BooleanField(default=False)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_products")


class FallbackPriceBatch(TimestampedModel):
    source_file = models.CharField(max_length=255)
    source_sha256 = models.CharField(max_length=64, unique=True)
    sheet_name = models.CharField(max_length=100)
    source_row_count = models.PositiveIntegerField()
    is_active = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["is_active"], condition=models.Q(is_active=True), name="mall_one_active_fallback_price_batch",
        )]


class FallbackMaterialPrice(models.Model):
    batch = models.ForeignKey(FallbackPriceBatch, on_delete=models.PROTECT, related_name="materials")
    kingdee_code = models.CharField(max_length=128)
    name = models.CharField(max_length=255, blank=True)
    model = models.CharField(max_length=255, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    material_attribute = models.CharField(max_length=64, blank=True)
    # Decimal strings preserve the workbook precision; rounding occurs only
    # when a price is proposed for the mall's two-decimal scheme fields.
    prices = models.JSONField(default=dict)
    conflicts = models.JSONField(default=dict)
    source_rows = models.JSONField(default=list)
    revision = models.PositiveIntegerField(default=0)
    is_deleted = models.BooleanField(default=False)
    updated_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["batch", "kingdee_code"], condition=models.Q(is_deleted=False),
            name="mall_fallback_active_code_unique",
        )]


class ProductPrice(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prices")
    guide_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=10, default="CNY")
    effective_at = models.DateTimeField(auto_now_add=True)
    remark = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)


class ProductMedia(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    type = models.CharField(max_length=20, default="image")
    url = models.CharField(max_length=500)
    filename = models.CharField(max_length=200, blank=True)
    size = models.PositiveBigIntegerField(null=True, blank=True)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class ProductAttribute(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="attributes")
    attr_key = models.CharField(max_length=100)
    attr_value = models.CharField(max_length=500, blank=True)
    attr_group = models.CharField(max_length=100, blank=True)
    sort_order = models.IntegerField(default=0)


class Customer(TimestampedModel):
    name = models.CharField(max_length=200, db_index=True)
    owner = models.ForeignKey(AppUser, on_delete=models.PROTECT, related_name="customers")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    is_deleted = models.BooleanField(default=False, db_index=True)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_customers")


class Opportunity(TimestampedModel):
    CRM_STATUS_ACTIVE = "进行中"
    CRM_STATUS_FAILED = "失败/放弃"
    CRM_STATUS_CHOICES = [
        (CRM_STATUS_ACTIVE, CRM_STATUS_ACTIVE),
        (CRM_STATUS_FAILED, CRM_STATUS_FAILED),
    ]

    source_opportunity_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    # Mall-local projects imported from an order keep their own document-number
    # identity while contributing amounts back to the related CRM opportunity.
    linked_crm_opportunity_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    source_customer_id = models.CharField(max_length=64, blank=True, db_index=True)
    name = models.CharField(max_length=200, db_index=True)
    customer_name = models.CharField(max_length=200)
    stage = models.CharField(max_length=30, default="new", db_index=True)
    crm_status = models.CharField(
        max_length=32,
        choices=CRM_STATUS_CHOICES,
        default=CRM_STATUS_ACTIVE,
        db_index=True,
    )
    owner = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.PROTECT, related_name="opportunities")
    crm_owner_override = models.ForeignKey(
        AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="crm_owner_overrides",
    )
    crm_owner_name = models.CharField(max_length=200, blank=True, default="")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL)
    participants = models.JSONField(default=list, blank=True)
    participant_names = models.JSONField(default=list, blank=True)
    source_department = models.JSONField(default=dict, blank=True)
    crm_raw_snapshot = models.JSONField(default=dict, blank=True)
    crm_synced_at = models.DateTimeField(null=True, blank=True)
    customer_province = models.CharField(max_length=128, blank=True)
    customer_city = models.CharField(max_length=128, blank=True)
    lead_source = models.CharField(max_length=64, blank=True)
    opportunity_source = models.CharField(max_length=128, blank=True)
    lecai_announcement_id = models.CharField(max_length=128, blank=True)
    order_type = models.CharField(max_length=50, blank=True)
    project_time = models.CharField(max_length=64, blank=True)
    project_start_date = models.DateField(null=True, blank=True)
    project_end_date = models.DateField(null=True, blank=True)
    expected_completion_start_date = models.DateField(null=True, blank=True)
    expected_close_date = models.DateField(null=True, blank=True)
    deadline_must_finish = models.BooleanField(default=False)
    expected_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # CRM owns expected_amount; this field records the latest saved solution total.
    solution_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    # Current solution total for self-owned products at A1 cost, exposed to CRM.
    own_product_a1_total = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    our_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    crm_total_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    success_rate = models.PositiveSmallIntegerField(null=True, blank=True)
    key_contact = models.CharField(max_length=200, blank=True)
    project_overview = models.TextField(blank=True)
    requirement_description = models.TextField(blank=True)
    classroom_count = models.PositiveIntegerField(null=True, blank=True)
    current_stage_description = models.TextField(blank=True)
    our_situation = models.TextField(blank=True)
    our_products = models.TextField(blank=True)
    cannot_participate_reason = models.TextField(blank=True)
    competitor_info = models.TextField(blank=True)
    dealer_info = models.TextField(blank=True)
    party_info = models.TextField(blank=True)
    bid_time = models.CharField(max_length=64, blank=True)
    bid_remark = models.TextField(blank=True)
    win_record = models.TextField(blank=True)
    contract_attachments = models.JSONField(default=list, blank=True)
    contract_info = models.TextField(blank=True)
    failure_reason = models.TextField(blank=True)
    project_situation = models.CharField(max_length=64, blank=True)
    bid_control_level = models.CharField(max_length=64, blank=True)
    bid_score_level = models.CharField(max_length=64, blank=True)
    bid_strategy = models.TextField(blank=True)
    integration_work_types = models.JSONField(default=list, blank=True)
    integration_engineering_area = models.CharField(max_length=64, blank=True)
    integration_wiring_classrooms = models.CharField(max_length=64, blank=True)
    integration_equipment_classrooms = models.CharField(max_length=64, blank=True)
    integration_furniture_classrooms = models.CharField(max_length=64, blank=True)
    cable_included = models.CharField(max_length=16, blank=True)
    cable_participatable = models.CharField(max_length=16, blank=True)
    cable_not_participate_reason = models.TextField(blank=True)
    is_favorite = models.BooleanField(default=False)
    is_pinned = models.BooleanField(default=False)
    presales_completed = models.BooleanField(default=False, db_index=True)
    is_deleted = models.BooleanField(default=False)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_opportunities")

    @property
    def is_history(self):
        return self.presales_completed or self.crm_status == self.CRM_STATUS_FAILED


class Solution(TimestampedModel):
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="solutions")
    name = models.CharField(max_length=200)
    status = models.CharField(max_length=20, default="draft")
    discount = models.DecimalField(max_digits=7, decimal_places=4, default=1)
    sales_margin_rate = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    dealer_margin_rate = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    budget_discount_rate = models.DecimalField(max_digits=14, decimal_places=4, default=0)
    classroom_configs = models.JSONField(default=dict, blank=True)
    quote_units = models.JSONField(default=list, blank=True)
    a1_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    dealer_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bid_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    budget_price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    bid_adjusted_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    remark = models.TextField(blank=True)
    change_description = models.TextField(blank=True)
    is_current = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)
    repository_id = models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)
    version_no = models.PositiveIntegerField(default=0)
    base_version = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="derived_versions")
    review_status = models.CharField(max_length=20, default="draft", db_index=True)
    submitted_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="submitted_solution_versions")
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_solution_versions")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_comment = models.TextField(blank=True)
    opportunity_snapshot = models.JSONField(default=dict, blank=True)
    # User-entered commercial targets shown alongside calculated quote figures.
    quote_targets = models.JSONField(default=dict, blank=True)
    # Optional logistics and on-site service charges. Each row records whether
    # the fee is enabled and whether it is borne by the scheme or the customer.
    auxiliary_fees = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["repository_id", "version_no"], name="unique_solution_repository_version"),
            models.UniqueConstraint(
                fields=["repository_id"],
                condition=models.Q(is_current=True),
                name="unique_current_solution_version",
            ),
        ]


class SolutionAuxiliaryFees(TimestampedModel):
    """Public fees shared by all versions of one solution repository."""

    repository_id = models.UUIDField(unique=True)
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="solution_auxiliary_fees")
    payload = models.JSONField(default=dict, blank=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)


class SolutionAnomalyReview(models.Model):
    """Current decision per version; every manual change is kept in AuditLog."""

    solution = models.OneToOneField(Solution, on_delete=models.CASCADE, related_name="anomaly_review")
    content_revision = models.CharField(max_length=64)
    reason = models.TextField()
    # The legacy single reason remains as a compatibility summary. The
    # authoritative collaborative entries are stored per business role.
    role_notes = models.JSONField(default=dict, blank=True)
    # Compatibility storage from 0074. Read together with role_notes; no
    # reconfirmation is required. New writes consolidate into role_notes.
    historical_role_notes = models.JSONField(default=dict, blank=True)
    anomaly_snapshot = models.JSONField(default=list)
    reviewer_user_id = models.CharField(max_length=128)
    reviewer_name = models.CharField(max_length=80)
    actor_user_id = models.CharField(max_length=128, blank=True)
    actor_name = models.CharField(max_length=80, blank=True)
    source_service = models.CharField(max_length=100, default="maijie-mall")
    request_key = models.CharField(max_length=128, blank=True)
    reviewed_at = models.DateTimeField(auto_now_add=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveBigIntegerField(default=1)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_request = models.JSONField(default=dict, blank=True)


class SolutionItem(TimestampedModel):
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    snapshot_json = models.JSONField(default=dict)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    discount = models.DecimalField(max_digits=7, decimal_places=4, default=1)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    a1_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    a0_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    bom_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    dealer_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actual_factory_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    dealer_margin_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    budget_audit_margin_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    bid_unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    bid_adjustment = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    remark = models.TextField(blank=True)
    sort_order = models.IntegerField(default=0)
    classroom_type = models.CharField(max_length=100, blank=True)
    lineage_key = models.UUIDField(default=uuid.uuid4, db_index=True, editable=False)


class SolutionWorkingDraft(TimestampedModel):
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="working_drafts")
    user = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="solution_working_drafts")
    updated_by = models.ForeignKey(
        AppUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_solution_working_drafts",
    )
    is_shared = models.BooleanField(default=False, db_index=True)
    revision = models.PositiveBigIntegerField(default=1)
    payload = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["solution", "user"], name="unique_solution_working_draft"),
            models.UniqueConstraint(
                fields=["solution"],
                condition=models.Q(is_shared=True),
                name="unique_shared_solution_working_draft",
            ),
        ]


class SolutionTemplateCategory(TimestampedModel):
    name = models.CharField(max_length=100)
    scope = models.CharField(max_length=20, choices=[("company", "公司模板"), ("personal", "我的模板")], db_index=True)
    owner = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.CASCADE, related_name="solution_template_categories")
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_template_categories")
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(scope="personal", owner__isnull=False) | models.Q(scope="company", owner__isnull=True)),
                name="mall_tpl_cat_scope_owner",
            ),
            models.UniqueConstraint(fields=["name"], condition=models.Q(scope="company", is_deleted=False), name="mall_tpl_cat_company_name_uniq"),
            models.UniqueConstraint(fields=["owner", "name"], condition=models.Q(scope="personal", is_deleted=False), name="mall_tpl_cat_owner_name_uniq"),
        ]


class SolutionTemplate(TimestampedModel):
    SCOPE_PERSONAL = "personal"
    SCOPE_COMPANY = "company"
    SCOPE_CHOICES = [
        (SCOPE_PERSONAL, "我的模板"),
        (SCOPE_COMPANY, "公司模板"),
    ]
    BUSINESS_PRODUCT = "product"
    BUSINESS_PROJECT = "project"
    BUSINESS_CHOICES = [
        (BUSINESS_PRODUCT, "产品销售"),
        (BUSINESS_PROJECT, "项目销售"),
    ]

    name = models.CharField(max_length=200)
    scope = models.CharField(max_length=20, choices=SCOPE_CHOICES, db_index=True)
    business_type = models.CharField(max_length=20, choices=BUSINESS_CHOICES, db_index=True)
    category = models.ForeignKey(SolutionTemplateCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="templates")
    usage_scenarios = models.TextField(blank=True, default="")
    main_equipment = models.TextField(blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    variant_group = models.UUIDField(null=True, blank=True, db_index=True)
    variant_group_name = models.CharField(max_length=200, blank=True, default="")
    payload = models.JSONField(default=dict)
    owner = models.ForeignKey(
        AppUser,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="solution_templates",
    )
    source_solution = models.ForeignKey(
        Solution,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="derived_templates",
    )
    created_by = models.ForeignKey(
        AppUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_solution_templates",
    )
    updated_by = models.ForeignKey(
        AppUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_solution_templates",
    )
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["sort_order", "-created_at", "-id"]
        indexes = [
            models.Index(fields=["scope", "business_type", "is_deleted"], name="mall_tpl_scope_type_idx"),
            models.Index(fields=["owner", "is_deleted"], name="mall_tpl_owner_live_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                check=(
                    models.Q(scope="personal", owner__isnull=False)
                    | models.Q(scope="company", owner__isnull=True)
                ),
                name="solution_template_scope_owner",
            ),
        ]


class SolutionTemplateWorkingDraft(TimestampedModel):
    template = models.ForeignKey(SolutionTemplate, on_delete=models.CASCADE, related_name="working_drafts")
    user = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="solution_template_working_drafts")
    payload = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["template", "user"],
                name="unique_solution_template_working_draft",
            ),
        ]


class Task(TimestampedModel):
    opportunity = models.ForeignKey(Opportunity, null=True, blank=True, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=200)
    content = models.TextField(blank=True)
    due_date = models.DateField(null=True, blank=True)
    priority = models.CharField(max_length=20, default="normal")
    status = models.CharField(max_length=20, default="pending")
    task_type = models.CharField(max_length=50, default="manual", db_index=True)
    reference_type = models.CharField(max_length=50, blank=True, db_index=True)
    reference_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    workflow_node = models.CharField(max_length=50, blank=True, db_index=True)
    reject_count = models.PositiveIntegerField(default=0)
    redo_count = models.PositiveIntegerField(default=0)
    history = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_tasks")
    assigned_to = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_tasks")


class TempProduct(models.Model):
    name = models.CharField(max_length=200)
    import_fingerprint = models.CharField(max_length=64, blank=True, default="", db_index=True)
    # Mall-owned type label, independent of the archive category tree.
    product_type = models.CharField("产品类型（临时）", max_length=200, blank=True, default="")
    full_name = models.CharField(max_length=255, blank=True)
    kingdee_code = models.CharField(max_length=128, blank=True)
    lifecycle = models.CharField(max_length=64, blank=True)
    packaging_method = models.TextField(blank=True)
    configuration_info = models.TextField(blank=True)
    package_size = models.JSONField(default=dict, blank=True)
    gross_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    optional_product_archive_ids = models.JSONField(default=list, blank=True)
    sku = models.CharField(max_length=100, blank=True)
    model = models.CharField(max_length=100, blank=True)
    brand = models.CharField(max_length=100, blank=True)
    category = models.CharField(max_length=50, blank=True)
    target_category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL)
    target_mall_catalog = models.ForeignKey(ProductCatalog, null=True, blank=True, on_delete=models.SET_NULL)
    unit = models.CharField(max_length=20, default="台")
    supplier = models.CharField(max_length=200, blank=True)
    purchase_cycle = models.CharField(max_length=50, blank=True)
    guide_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    tags = models.CharField(max_length=500, blank=True)
    usage_guide = models.TextField(blank=True)
    description = models.TextField(blank=True)
    specs = models.TextField(blank=True)
    archive_parameters = models.JSONField(default=list, blank=True)
    internal_remark = models.TextField(blank=True)
    customization_config = models.JSONField(null=True, blank=True)
    image_url = models.CharField(max_length=500, blank=True)
    attrs = models.JSONField(default=list, blank=True)
    converted = models.BooleanField(default=False)
    converted_product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    converted_product_archive_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    conversion_status = models.CharField(max_length=30, default="temp")
    conversion_note = models.TextField(blank=True)
    conversion_requested_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="conversion_requests")
    conversion_requested_at = models.DateTimeField(null=True, blank=True)
    conversion_review_note = models.TextField(blank=True)
    conversion_reviewed_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="conversion_reviews")
    conversion_reviewed_at = models.DateTimeField(null=True, blank=True)
    remark = models.TextField(blank=True)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL, related_name="temp_products")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TempProductConversionRequest(TimestampedModel):
    request_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    temp_product = models.ForeignKey(
        TempProduct,
        on_delete=models.CASCADE,
        related_name="conversion_requests",
    )
    revision = models.PositiveIntegerField()
    status = models.CharField(max_length=20, default="pending", db_index=True)
    snapshot = models.JSONField(default=dict)
    submission_note = models.TextField(blank=True)
    submitted_by = models.ForeignKey(
        AppUser,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submitted_temp_product_conversions",
    )
    submitted_user_id = models.CharField(max_length=128, blank=True)
    submitted_user_name = models.CharField(max_length=80, blank=True)
    submitted_at = models.DateTimeField()
    reviewer_user_id = models.CharField(max_length=128, blank=True)
    reviewer_name = models.CharField(max_length=80, blank=True)
    reviewer_actor_user_id = models.CharField(max_length=128, blank=True)
    reviewer_actor_name = models.CharField(max_length=80, blank=True)
    review_note = models.TextField(blank=True)
    archive_product_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    archive_product = models.JSONField(default=dict, blank=True)
    caller_service = models.CharField(max_length=100, blank=True)
    caller_app_id = models.CharField(max_length=128, blank=True)
    callback_request_id = models.CharField(max_length=64, blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True)
    decision_payload = models.JSONField(default=dict, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["temp_product", "revision"],
                name="unique_temp_product_conversion_revision",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "id"], name="mall_conv_status_id_idx"),
        ]


class CartItem(TimestampedModel):
    user = models.ForeignKey(AppUser, on_delete=models.CASCADE, related_name="cart_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    selected = models.BooleanField(default=True)
    sku_attrs = models.JSONField(default=list, blank=True)
    snapshot_json = models.JSONField(default=dict, blank=True)


class PresalesRecord(TimestampedModel):
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="presales_records")
    kind = models.CharField(max_length=30, db_index=True)
    status = models.CharField(max_length=30, default="pending")
    payload = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)


class AuditLog(models.Model):
    object_type = models.CharField(max_length=50, db_index=True)
    object_id = models.PositiveBigIntegerField(db_index=True)
    action = models.CharField(max_length=50)
    operator = models.ForeignKey(AppUser, null=True, blank=True, on_delete=models.SET_NULL)
    operator_name = models.CharField(max_length=80, blank=True)
    before_json = models.JSONField(null=True, blank=True)
    after_json = models.JSONField(null=True, blank=True)
    change_summary = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
