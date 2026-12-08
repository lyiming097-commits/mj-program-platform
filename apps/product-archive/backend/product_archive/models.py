import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone


BASE_BOM_WORKSHOP_PROCESS_OPTIONS = (
    "钣金下料",
    "钣金折弯",
    "钣金五金",
    "钣金焊接",
    "钣金喷塑",
    "木工",
    "装配",
)


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ProductArchiveProduct(TimeStampedModel):
    PRODUCT_ATTRIBUTE_NORMAL = "普通产品"
    PRODUCT_ATTRIBUTE_RECOMMENDED = "推荐产品"
    PRODUCT_ATTRIBUTE_TRAFFIC = "流量产品"
    PRODUCT_ATTRIBUTE_STAR = "明星产品"
    PRODUCT_ATTRIBUTE_CHOICES = (
        (PRODUCT_ATTRIBUTE_NORMAL, PRODUCT_ATTRIBUTE_NORMAL),
        (PRODUCT_ATTRIBUTE_RECOMMENDED, PRODUCT_ATTRIBUTE_RECOMMENDED),
        (PRODUCT_ATTRIBUTE_TRAFFIC, PRODUCT_ATTRIBUTE_TRAFFIC),
        (PRODUCT_ATTRIBUTE_STAR, PRODUCT_ATTRIBUTE_STAR),
    )

    kingdee_code = models.CharField(max_length=128, null=True, blank=True, unique=True)
    name = models.CharField(max_length=255, blank=True)
    short_name = models.CharField(max_length=255, blank=True)
    model = models.CharField(max_length=255, blank=True)
    brand = models.CharField(max_length=128, blank=True)
    unit = models.CharField(max_length=64, blank=True)
    product_domain = models.CharField(max_length=128, blank=True, db_index=True)
    level_two = models.CharField(max_length=128, blank=True, db_index=True)
    category = models.CharField(max_length=128, blank=True, db_index=True)
    level_four = models.CharField(max_length=128, blank=True, default="", db_index=True)
    category_node = models.ForeignKey(
        "ProductArchiveCategory",
        db_column="category_node_id",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="products",
    )
    status = models.CharField(max_length=64, blank=True, db_index=True)
    lifecycle = models.CharField(max_length=64, blank=True)
    product_attribute = models.CharField(
        max_length=16,
        choices=PRODUCT_ATTRIBUTE_CHOICES,
        default=PRODUCT_ATTRIBUTE_NORMAL,
        db_index=True,
    )
    owner = models.CharField(max_length=128, blank=True)
    # Internal mall compatibility metadata; deliberately excluded from field settings.
    screen_count = models.PositiveSmallIntegerField(
        null=True, blank=True, editable=False, choices=((1, "单屏"), (2, "双屏")),
    )
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_product"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(screen_count__isnull=True) | models.Q(screen_count__in=(1, 2)),
                name="ck_pa_product_screen_count",
            ),
        ]

    def __str__(self):
        return f"{self.name or self.kingdee_code or self.pk}"


class ProductArchivePriceModification(TimeStampedModel):
    """Shared price workspace; only publishing writes to the product."""

    product = models.OneToOneField(ProductArchiveProduct, on_delete=models.CASCADE, related_name="price_modification")
    status = models.CharField(max_length=16, default="draft", choices=(("draft", "草稿"), ("submitted", "待发布"), ("published", "已发布")))
    price_info = models.JSONField(default=dict)
    remarks = models.JSONField(default=dict)
    review_ready = models.BooleanField(default=False)
    base_revision = models.CharField(max_length=64)
    updated_by = models.CharField(max_length=128, blank=True)
    submitted_by = models.CharField(max_length=128, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_by = models.CharField(max_length=128, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_price_modification"
        constraints = [models.CheckConstraint(condition=models.Q(status__in=("draft", "submitted", "published")), name="ck_pa_price_mod_status")]


class ProductArchivePriceSubmission(TimeStampedModel):
    """Saved stage prices; every stage can start from the formal catalog."""

    product = models.ForeignKey(ProductArchiveProduct, on_delete=models.CASCADE, related_name="price_submissions")
    price_info = models.JSONField(default=dict)
    remarks = models.JSONField(default=dict)
    review_ready = models.BooleanField(default=False)
    draft_price_info = models.JSONField(default=dict)
    draft_remarks = models.JSONField(default=dict)
    stage = models.CharField(max_length=16, default="validation", choices=(("validation", "价格校验"), ("approval", "价格审核")), db_index=True)
    source = models.CharField(max_length=16, default="upstream", choices=(("upstream", "下级提交"), ("direct", "本阶段发起")))
    locally_edited = models.BooleanField(default=False)
    base_revision = models.CharField(max_length=64)
    draft_revision = models.CharField(max_length=64)
    submitted_by = models.CharField(max_length=128)
    submitted_by_name = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_price_submission"
        constraints = [models.UniqueConstraint(fields=["product", "stage"], name="uq_pa_price_submission_stage")]


class ProductArchivePriceWorkflowSettings(TimeStampedModel):
    """Stage owners and release recipients shared by all product domains."""

    owners = models.JSONField(default=dict)
    release_recipients = models.JSONField(default=list)
    owner_scopes = models.JSONField(default=dict)
    release_recipient_scopes = models.JSONField(default=dict)
    updated_by = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_price_workflow_settings"


class ProductArchivePriceNotification(TimeStampedModel):
    """One immutable handoff or release reminder per configured recipient."""

    event_id = models.UUIDField()
    message_request_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    stage = models.CharField(max_length=16, choices=(("validation", "价格校验"), ("approval", "价格审核"), ("release", "发版通知")))
    user_id = models.CharField(max_length=128)
    message = models.JSONField(default=dict)
    status = models.CharField(max_length=16, default="pending")
    result = models.JSONField(default=dict)
    error_code = models.CharField(max_length=128, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    lease_until = models.DateTimeField(null=True, blank=True)
    lease_token = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_price_notification"
        constraints = [models.UniqueConstraint(fields=["event_id", "user_id"], name="pa_price_notice_event_user")]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="pa_price_notice_due")]


class ProductArchivePriceRelease(models.Model):
    """Immutable price publication with the before/after values for each product."""

    product_domain = models.CharField(max_length=128, db_index=True)
    published_by = models.CharField(max_length=128)
    published_by_name = models.CharField(max_length=128, blank=True)
    published_at = models.DateTimeField(auto_now_add=True)
    products = models.JSONField(default=list)

    class Meta:
        db_table = "product_archive_price_release"
        ordering = ["-id"]


class ProductArchivePriceChangeSettings(TimeStampedModel):
    revision = models.PositiveIntegerField(default=1)
    scopes = models.JSONField(default=dict)
    updated_by = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_price_change_settings"


class ProductArchivePriceChangeFlow(TimeStampedModel):
    """One initiator's immutable submitted batch, with two approval stages."""

    title = models.CharField(max_length=120)
    reason = models.TextField(blank=True)
    initiator_id = models.CharField(max_length=128, db_index=True)
    initiator_name = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=16, default="draft", db_index=True)
    entry_stage = models.CharField(max_length=16, blank=True, default="")
    revision = models.PositiveIntegerField(default=1)
    round = models.PositiveIntegerField(default=0)
    products = models.JSONField(default=list)
    approvers = models.JSONField(default=dict)
    events = models.JSONField(default=list)
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_price_change_flow"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=("draft", "first", "second", "published", "rejected", "withdrawn", "ignored")), name="ck_pa_price_flow_status"),
            models.CheckConstraint(condition=models.Q(entry_stage__in=("", "initiation", "first", "second")), name="ck_pa_price_flow_entry_stage"),
        ]


class ProductArchivePriceChangeApproval(TimeStampedModel):
    flow = models.ForeignKey(ProductArchivePriceChangeFlow, on_delete=models.CASCADE, related_name="approvals")
    round = models.PositiveIntegerField()
    stage = models.CharField(max_length=8)
    user_id = models.CharField(max_length=128, db_index=True)
    name = models.CharField(max_length=128, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    skipped = models.BooleanField(default=False)
    comment = models.TextField(blank=True)

    class Meta:
        db_table = "product_archive_price_change_approval"
        constraints = [models.UniqueConstraint(fields=["flow", "round", "stage", "user_id"], name="uq_pa_price_flow_approval")]


class ProductArchivePriceChangeProduct(TimeStampedModel):
    """Independent, versioned product proposal; the flow remains its source batch."""

    flow = models.ForeignKey(ProductArchivePriceChangeFlow, on_delete=models.CASCADE, related_name="product_proposals")
    product_id = models.PositiveBigIntegerField(db_index=True)
    snapshot = models.JSONField(default=dict)
    stage = models.CharField(max_length=16, default="initiation", db_index=True)
    status = models.CharField(max_length=16, default="draft", db_index=True)
    revision = models.PositiveIntegerField(default=1)
    round = models.PositiveIntegerField(default=0)
    approvers = models.JSONField(default=dict)
    approvals = models.JSONField(default=list)
    events = models.JSONField(default=list)
    base_publication = models.PositiveBigIntegerField(default=0)
    active = models.BooleanField(default=True)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="merged_sources")
    superseded_by = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="superseded_sources")
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_price_change_product"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["flow", "product_id"], name="uq_pa_pc_product_flow"),
            models.CheckConstraint(condition=models.Q(stage__in=("initiation", "first", "second")), name="ck_pa_pc_product_stage"),
            models.CheckConstraint(condition=models.Q(status__in=("draft", "first", "second", "published", "rejected", "withdrawn", "superseded", "ignored")), name="ck_pa_pc_product_status"),
        ]
        indexes = [models.Index(fields=["product_id", "stage", "status"], name="pa_pc_product_queue")]


class ProductArchivePriceChangePublication(models.Model):
    """Every workflow publication advances an epoch, including unchanged prices."""

    product_id = models.PositiveBigIntegerField(db_index=True)
    proposal = models.ForeignKey(ProductArchivePriceChangeProduct, null=True, on_delete=models.SET_NULL, related_name="publications")
    published_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "product_archive_price_change_publication"
        ordering = ["-id"]


class ProductArchiveProductOptionalGroup(TimeStampedModel):
    SELECTION_SINGLE = "single"
    SELECTION_MULTIPLE = "multiple"
    SELECTION_TYPE_CHOICES = (
        (SELECTION_SINGLE, "单选"),
        (SELECTION_MULTIPLE, "多选"),
    )

    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="optional_groups",
    )
    name = models.CharField(max_length=128)
    selection_type = models.CharField(
        max_length=16,
        choices=SELECTION_TYPE_CHOICES,
        default=SELECTION_MULTIPLE,
    )
    required = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_product_optional_group"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "name"],
                name="uq_pa_product_optional_group_name",
            ),
        ]
        indexes = [
            models.Index(
                fields=["product", "sort_order"],
                name="idx_pa_product_optional_groups",
            ),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.name}"


class ProductArchiveProductOptionalItem(TimeStampedModel):
    group = models.ForeignKey(
        ProductArchiveProductOptionalGroup,
        db_column="group_id",
        on_delete=models.CASCADE,
        related_name="items",
    )
    option_product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="option_product_id",
        on_delete=models.PROTECT,
        related_name="optional_group_items",
    )
    quantity = models.DecimalField(max_digits=16, decimal_places=4, default=1)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_product_optional_item"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["group", "option_product"],
                name="uq_pa_optional_group_product",
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="ck_pa_optional_item_quantity_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=["group", "sort_order"],
                name="idx_pa_optional_group_items",
            ),
            models.Index(
                fields=["option_product"],
                name="idx_pa_optional_item_product",
            ),
        ]

    def __str__(self):
        return f"{self.group_id}:{self.option_product_id}"


def generate_product_archive_commodity_key():
    return f"commodity-{uuid.uuid4().hex}"


def generate_product_archive_commodity_field_key():
    return f"commodity-field-{uuid.uuid4().hex}"


def generate_product_archive_commodity_option_key():
    return f"commodity-option-{uuid.uuid4().hex}"


class ProductArchiveCommodity(TimeStampedModel):
    ATTRIBUTE_ECONOMY = "经济型商品"
    ATTRIBUTE_NORMAL = "普通商品"
    ATTRIBUTE_RECOMMENDED = "推荐商品"
    ATTRIBUTE_COST_EFFECTIVE = "性价比王"
    ATTRIBUTE_STAR = "明星商品"
    ATTRIBUTE_PRIMARY = "主推"
    ATTRIBUTE_SECONDARY = "次推"
    ATTRIBUTE_ALTERNATIVE = "备选"
    ATTRIBUTE_PENDING = "待评估"
    PARTNER_ATTRIBUTE_CHOICES = tuple((value, value) for value in (
        ATTRIBUTE_PRIMARY, ATTRIBUTE_SECONDARY, ATTRIBUTE_ALTERNATIVE, ATTRIBUTE_PENDING,
    ))
    STANDARD_ATTRIBUTE_CHOICES = (
        (ATTRIBUTE_ECONOMY, ATTRIBUTE_ECONOMY),
        (ATTRIBUTE_NORMAL, ATTRIBUTE_NORMAL),
        (ATTRIBUTE_RECOMMENDED, ATTRIBUTE_RECOMMENDED),
        (ATTRIBUTE_COST_EFFECTIVE, ATTRIBUTE_COST_EFFECTIVE),
        (ATTRIBUTE_STAR, ATTRIBUTE_STAR),
    )

    ATTRIBUTE_CHOICES = STANDARD_ATTRIBUTE_CHOICES + PARTNER_ATTRIBUTE_CHOICES

    name = models.CharField(max_length=255)
    short_name = models.CharField(max_length=128)
    key = models.CharField(
        max_length=96,
        unique=True,
        default=generate_product_archive_commodity_key,
        editable=False,
    )
    status = models.CharField(max_length=16, default="启用", db_index=True)
    commodity_attribute = models.CharField(
        max_length=16,
        choices=ATTRIBUTE_CHOICES,
        default=ATTRIBUTE_NORMAL,
        db_index=True,
    )
    representative_product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="representative_product_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="represented_commodities",
    )
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        db_table = "product_archive_commodity"
        ordering = ["short_name", "name", "id"]
        indexes = [
            models.Index(fields=["deleted_at", "short_name"], name="idx_pa_commodity_active_name"),
        ]

    def __str__(self):
        return self.short_name or self.name


class ProductArchiveCommodityProduct(TimeStampedModel):
    commodity = models.ForeignKey(
        ProductArchiveCommodity,
        db_column="commodity_id",
        on_delete=models.CASCADE,
        related_name="product_bindings",
    )
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="commodity_bindings",
    )
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "product_archive_commodity_product"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["commodity", "product"],
                name="uq_pa_commodity_product_pair",
            ),
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_active=True),
                name="uq_pa_active_commodity_product",
            ),
        ]
        indexes = [
            models.Index(fields=["commodity", "is_active", "sort_order"], name="idx_pa_commodity_products"),
            models.Index(fields=["product", "is_active"], name="idx_pa_product_commodity"),
        ]

    def __str__(self):
        return f"{self.commodity_id}:{self.product_id}"


class ProductArchiveCommodityField(TimeStampedModel):
    FIELD_TYPE_SINGLE_SELECT = "single_select"
    FIELD_TYPE_CHOICES = ((FIELD_TYPE_SINGLE_SELECT, "单选"),)

    commodity = models.ForeignKey(
        ProductArchiveCommodity,
        db_column="commodity_id",
        on_delete=models.CASCADE,
        related_name="fields",
    )
    key = models.CharField(
        max_length=96,
        default=generate_product_archive_commodity_field_key,
    )
    name = models.CharField(max_length=128)
    field_type = models.CharField(
        max_length=32,
        choices=FIELD_TYPE_CHOICES,
        default=FIELD_TYPE_SINGLE_SELECT,
    )
    required = models.BooleanField(default=True)
    enabled = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_commodity_field"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["commodity", "key"],
                name="uq_pa_commodity_field_key",
            ),
            models.UniqueConstraint(
                fields=["commodity", "name"],
                name="uq_pa_commodity_field_name",
            ),
            models.CheckConstraint(
                condition=models.Q(required=True),
                name="ck_pa_commodity_field_required",
            ),
        ]
        indexes = [
            models.Index(fields=["commodity", "enabled", "sort_order"], name="idx_pa_commodity_fields"),
        ]

    def __str__(self):
        return f"{self.commodity_id}:{self.name}"


class ProductArchiveCommodityOption(TimeStampedModel):
    field = models.ForeignKey(
        ProductArchiveCommodityField,
        db_column="field_id",
        on_delete=models.CASCADE,
        related_name="options",
    )
    key = models.CharField(
        max_length=96,
        default=generate_product_archive_commodity_option_key,
    )
    label = models.CharField(max_length=128)
    enabled = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_commodity_option"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["field", "key"],
                name="uq_pa_commodity_option_key",
            ),
            models.UniqueConstraint(
                fields=["field", "label"],
                name="uq_pa_commodity_option_label",
            ),
        ]
        indexes = [
            models.Index(fields=["field", "enabled", "sort_order"], name="idx_pa_commodity_options"),
        ]

    def __str__(self):
        return f"{self.field_id}:{self.label}"


class ProductArchiveProductCommodityValue(TimeStampedModel):
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="commodity_values",
    )
    field = models.ForeignKey(
        ProductArchiveCommodityField,
        db_column="field_id",
        on_delete=models.CASCADE,
        related_name="product_values",
    )
    option = models.ForeignKey(
        ProductArchiveCommodityOption,
        db_column="option_id",
        on_delete=models.PROTECT,
        related_name="product_values",
    )

    class Meta:
        db_table = "product_archive_product_commodity_value"
        ordering = ["field__sort_order", "field_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "field"],
                name="uq_pa_product_commodity_field",
            ),
        ]
        indexes = [
            models.Index(fields=["product", "field"], name="idx_pa_product_comm_values"),
            models.Index(fields=["option"], name="idx_pa_commodity_value_option"),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.field_id}:{self.option_id}"


class ProductArchiveParameter(TimeStampedModel):
    code = models.CharField(max_length=128, unique=True)
    bid = models.TextField(blank=True)
    tender = models.TextField(blank=True)
    scheme = models.TextField(blank=True)
    tag = models.CharField(max_length=64, blank=True, db_index=True)
    note = models.TextField(blank=True)
    product_ids = models.JSONField(default=list, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_parameter"
        ordering = ["id"]

    def __str__(self):
        return self.code


class ProductArchiveSensitiveWord(TimeStampedModel):
    word = models.CharField(max_length=255, unique=True)
    normalized_word = models.CharField(max_length=255, unique=True, db_index=True)
    created_by = models.CharField(max_length=64, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_sensitive_word"
        ordering = ["word", "id"]

    def __str__(self):
        return self.word


class ProductArchiveBaseBomMaterial(TimeStampedModel):
    material_code = models.CharField(max_length=128, unique=True)
    drawing_number = models.CharField(max_length=128, null=True, blank=True, unique=True)
    material_name = models.CharField(max_length=255)
    material_spec = models.CharField(max_length=500, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    material_category = models.CharField(max_length=16, blank=True, default="")
    supply_type = models.CharField(max_length=16, blank=True, default="")
    subject_level_one = models.CharField(max_length=128, blank=True, default="", db_index=True)
    subject_level_two = models.CharField(max_length=128, blank=True, default="", db_index=True)
    subject_level_three = models.CharField(max_length=128, blank=True, default="", db_index=True)
    material_status = models.CharField(max_length=16, default="启用", db_index=True)
    workshop_process = models.JSONField(default=list, blank=True)
    new_material_code = models.CharField(max_length=128, blank=True, default="")
    material_full_name = models.CharField(max_length=255, blank=True, default="")
    material_short_name = models.CharField(max_length=255, blank=True, default="")
    material_material = models.CharField(max_length=255, blank=True, default="")
    net_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    gross_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    timed_work_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    timed_work_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    piece_work_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    piece_work_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    part_cycle_days = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    processing_time_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    remark = models.TextField(blank=True)
    drawing_confirmed = models.BooleanField(default=False, db_index=True)
    drawing_confirmed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    drawing_confirmed_by = models.CharField(max_length=64, blank=True)
    drawing_confirmed_by_name = models.CharField(max_length=128, blank=True)
    workshop_sample_confirmed = models.BooleanField(default=False, db_index=True)
    workshop_sample_confirmed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    workshop_sample_confirmed_by = models.CharField(max_length=64, blank=True)
    workshop_sample_confirmed_by_name = models.CharField(max_length=128, blank=True)
    created_by = models.CharField(max_length=64, blank=True)
    created_by_name = models.CharField(max_length=128, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    updated_by_name = models.CharField(max_length=128, blank=True)
    deleted_by = models.CharField(max_length=64, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        db_table = "product_archive_base_bom_material"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["deleted_at", "id"], name="idx_pa_bom_deleted_id"),
            models.Index(fields=["created_at"], name="idx_pa_bom_created"),
        ]

    def __str__(self):
        return f"{self.material_code} {self.material_name}".strip()


class ProductArchiveStandardBom(TimeStampedModel):
    product = models.OneToOneField(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="standard_bom",
    )
    remark = models.TextField(blank=True)
    created_by = models.CharField(max_length=64, blank=True)
    created_by_name = models.CharField(max_length=128, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    updated_by_name = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_standard_bom"
        ordering = ["product_id"]

    def __str__(self):
        return str(self.product_id)


class ProductArchiveStandardBomNode(TimeStampedModel):
    NODE_COMPONENT = "component"
    NODE_PART = "part"
    NODE_MATERIAL = "material"
    NODE_PURCHASED = "purchased"
    NODE_STANDARD = "standard"
    NODE_PACKAGING = "packaging"
    NODE_TYPE_CHOICES = (
        (NODE_COMPONENT, "组件"),
        (NODE_PART, "零件"),
        (NODE_MATERIAL, "材料"),
        (NODE_PURCHASED, "外购件"),
        (NODE_STANDARD, "标准件"),
        (NODE_PACKAGING, "包装件"),
    )

    bom = models.ForeignKey(
        ProductArchiveStandardBom,
        db_column="bom_id",
        on_delete=models.CASCADE,
        related_name="nodes",
    )
    parent = models.ForeignKey(
        "self",
        db_column="parent_id",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    material = models.ForeignKey(
        ProductArchiveBaseBomMaterial,
        db_column="material_id",
        on_delete=models.PROTECT,
        related_name="standard_bom_nodes",
    )
    node_type = models.CharField(max_length=16, choices=NODE_TYPE_CHOICES, default=NODE_PART)
    quantity = models.DecimalField(max_digits=16, decimal_places=6, default=1)
    sort_order = models.PositiveIntegerField(default=0)
    remark = models.TextField(blank=True)
    source_level = models.CharField(max_length=32, blank=True)
    auxiliary_property = models.CharField(max_length=500, blank=True)
    material_property = models.CharField(max_length=64, blank=True)
    base_unit_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    usage_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    common_unit = models.CharField(max_length=64, blank=True)
    common_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    plan_percentage = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    scrap_rate = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    position_number = models.CharField(max_length=255, blank=True)
    blank_size = models.CharField(max_length=500, blank=True)
    blank_quantity = models.DecimalField(max_digits=20, decimal_places=6, null=True, blank=True)
    child_item_type = models.CharField(max_length=64, blank=True)
    operation_number = models.CharField(max_length=128, blank=True)
    operation_name = models.CharField(max_length=255, blank=True)
    workstation = models.CharField(max_length=255, blank=True)
    issue_warehouse = models.CharField(max_length=255, blank=True)
    critical_part_flag = models.CharField(max_length=32, blank=True)
    usage_status = models.CharField(max_length=64, blank=True)
    disabled_flag = models.CharField(max_length=32, blank=True)
    remark_1 = models.TextField(blank=True)
    remark_2 = models.TextField(blank=True)
    remark_3 = models.TextField(blank=True)
    backflush_flag = models.CharField(max_length=32, blank=True)
    skip_level_flag = models.CharField(max_length=32, blank=True)
    substitute_relation_flag = models.CharField(max_length=32, blank=True)
    source_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_standard_bom_node"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["bom", "parent", "sort_order"], name="idx_pa_std_bom_node_tree"),
            models.Index(fields=["material"], name="idx_pa_std_bom_node_material"),
        ]

    def __str__(self):
        return f"{self.bom_id}:{self.material_id}"


class ProductArchiveProductBomCombination(TimeStampedModel):
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="bom_combinations",
    )
    bom_group = models.ForeignKey(
        "ProductArchiveBomGroup",
        db_column="bom_group_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="product_combinations",
    )
    name = models.CharField(max_length=128)
    remark = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True)
    created_by_name = models.CharField(max_length=128, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    updated_by_name = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_product_bom_combination"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["product", "sort_order"], name="idx_pa_bom_combo_product_order"),
            models.Index(fields=["product", "bom_group", "sort_order"], name="idx_pa_bom_combo_group_order"),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.name}".strip()


class ProductArchiveProductBomCombinationItem(TimeStampedModel):
    combination = models.ForeignKey(
        ProductArchiveProductBomCombination,
        db_column="combination_id",
        on_delete=models.CASCADE,
        related_name="items",
    )
    material = models.ForeignKey(
        ProductArchiveBaseBomMaterial,
        db_column="material_id",
        on_delete=models.PROTECT,
        related_name="bom_combination_items",
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=4, default=1)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_product_bom_combination_item"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["combination", "material"],
                name="uq_pa_bom_combo_material",
            ),
        ]
        indexes = [
            models.Index(fields=["combination", "sort_order"], name="idx_pa_bom_combo_item_order"),
            models.Index(fields=["material"], name="idx_pa_bom_combo_item_material"),
        ]

    def __str__(self):
        return f"{self.combination_id}:{self.material_id}"


class ProductArchiveBomGroup(TimeStampedModel):
    name = models.CharField(max_length=128)
    scopes = models.JSONField(default=dict, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_bom_group"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name


class ProductArchiveBomPermission(TimeStampedModel):
    key = models.CharField(max_length=64, unique=True, default="default")
    administrator_scopes = models.JSONField(default=dict, blank=True)
    viewer_scopes = models.JSONField(default=dict, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_bom_permission"
        ordering = ["key"]

    def __str__(self):
        return self.key


class ProductArchiveProductParameter(TimeStampedModel):
    code = models.CharField(max_length=128, unique=True)
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="archive_parameters",
    )
    source_parameter = models.ForeignKey(
        ProductArchiveParameter,
        to_field="code",
        db_column="source_parameter_code",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="product_copies",
    )
    bid = models.TextField(blank=True)
    tender = models.TextField(blank=True)
    scheme = models.TextField(blank=True)
    tag = models.CharField(max_length=64, blank=True, db_index=True)
    note = models.TextField(blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_product_parameter"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_parameter", "product"],
                name="uq_product_parameter_source_product",
            ),
        ]

    def __str__(self):
        return self.code


class ProductArchiveInternalProductCreateRequest(TimeStampedModel):
    source_service = models.CharField(max_length=128)
    source_app_id = models.CharField(max_length=128, blank=True)
    idempotency_key = models.CharField(max_length=128)
    request_hash = models.CharField(max_length=64)
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    response_payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_internal_product_create_request"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["source_service", "idempotency_key"],
                name="uq_pa_internal_create_service_key",
            ),
        ]
        indexes = [
            models.Index(
                fields=["source_service", "created_at"],
                name="idx_pa_internal_create_service",
            ),
        ]

    def __str__(self):
        return f"{self.source_service}:{self.idempotency_key}"


class ProductArchiveCertificate(TimeStampedModel):
    code = models.CharField(max_length=128, unique=True)
    name = models.CharField(max_length=255, blank=True)
    material_type = models.CharField(max_length=64, blank=True, db_index=True)
    product_type = models.CharField(max_length=128, blank=True, db_index=True)
    material_tags = models.JSONField(default=list, blank=True)
    preview_text = models.TextField(blank=True)
    preview_url = models.TextField(blank=True)
    preview_file_name = models.CharField(max_length=500, blank=True)
    preview_file_type = models.CharField(max_length=128, blank=True)
    expire_date = models.CharField(max_length=64, blank=True)
    owner_product_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    product_ids = models.JSONField(default=list, blank=True)
    source = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=64, blank=True, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_certificate"
        ordering = ["id"]

    def __str__(self):
        return f"{self.name or self.code}"


class ProductArchiveCertificateProduct(TimeStampedModel):
    certificate = models.ForeignKey(
        ProductArchiveCertificate,
        to_field="code",
        db_column="certificate_code",
        on_delete=models.CASCADE,
        related_name="product_bindings",
    )
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="certificate_bindings",
    )
    is_owner = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "product_archive_certificate_product"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["certificate", "product"],
                name="uq_certificate_product_binding",
            ),
        ]

    def __str__(self):
        return f"{self.certificate_id}:{self.product_id}"


class ProductArchiveCategory(TimeStampedModel):
    key = models.CharField(max_length=128, unique=True)
    parent = models.ForeignKey(
        "self",
        db_column="parent_id",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="children",
    )
    name = models.CharField(max_length=128)
    level = models.PositiveSmallIntegerField(db_index=True)
    sort_order = models.PositiveIntegerField(default=0)
    introduction_media = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_category"
        ordering = ["level", "sort_order", "id"]
        indexes = [
            models.Index(fields=["parent", "sort_order"], name="idx_pa_category_parent_sort"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(parent__isnull=True),
                name="uq_pa_category_root_name",
            ),
            models.UniqueConstraint(
                fields=["parent", "name"],
                condition=models.Q(parent__isnull=False),
                name="uq_pa_category_sibling_name",
            ),
        ]

    def __str__(self):
        return self.name


class ProductArchiveCategoryTree(TimeStampedModel):
    """Deprecated serialized snapshot kept for compatibility with older clients."""

    key = models.CharField(max_length=64, unique=True, default="default")
    items = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "product_archive_category_tree"

    def __str__(self):
        return self.key


class ProductArchiveHistory(TimeStampedModel):
    code = models.CharField(max_length=128, unique=True)
    target_type = models.CharField(max_length=64, blank=True, db_index=True)
    target_id = models.CharField(max_length=128, blank=True, db_index=True)
    action = models.CharField(max_length=255, blank=True)
    operator = models.CharField(max_length=128, blank=True)
    time_text = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_history"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.target_type}:{self.target_id}:{self.action}"


class ProductArchiveFieldDefinition(TimeStampedModel):
    key = models.CharField(max_length=128, unique=True)
    label = models.CharField(max_length=128)
    field_type = models.CharField(max_length=32, default="text")
    is_system = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_field_definition"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.label}({self.key})"


class ProductArchiveDomainFieldConfig(TimeStampedModel):
    key = models.CharField(max_length=64, unique=True, default="default")
    items = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_domain_field_config"

    def __str__(self):
        return self.key


class ProductArchiveFieldPermissionGroup(TimeStampedModel):
    name = models.CharField(max_length=128)
    enabled = models.BooleanField(default=True)
    scopes = models.JSONField(default=dict, blank=True)
    field_permissions = models.JSONField(default=dict, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True)
    updated_by = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "product_archive_field_permission_group"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(name="系统管理员"),
                name="uniq_product_archive_system_admin_group",
            ),
        ]

    def __str__(self):
        return self.name


class ProductArchiveConfigurationRevision(TimeStampedModel):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)

    class Meta:
        db_table = "product_archive_configuration_revision"

    def __str__(self):
        return f"{self.key}:{self.revision}"


class ProductArchivePriceFactorDefault(TimeStampedModel):
    key = models.CharField(max_length=64, unique=True, default="default")
    a0_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.60"))
    a1_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.90"))
    salesperson_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1.00"))
    dealer_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.70"))
    budget_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("1.00"))
    market_factor = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0.70"))
    updated_by = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_price_factor_default"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(a0_factor__gt=0, a0_factor__lte=100)
                    & models.Q(a1_factor__gt=0, a1_factor__lte=100)
                    & models.Q(salesperson_factor__gt=0, salesperson_factor__lte=100)
                    & models.Q(dealer_factor__gt=0, dealer_factor__lte=100)
                    & models.Q(budget_factor__gt=0, budget_factor__lte=100)
                    & models.Q(market_factor__gt=0, market_factor__lte=100)
                ),
                name="ck_pa_price_factor_defaults_range",
            ),
        ]

    def __str__(self):
        return self.key


class ProductArchivePriceReviewPreference(TimeStampedModel):
    user_id = models.CharField(max_length=128, unique=True)
    hidden_fields = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "product_archive_price_review_preference"
        ordering = ["user_id"]

    def __str__(self):
        return self.user_id


class ProductArchiveProductListPreference(TimeStampedModel):
    user_id = models.CharField(max_length=128, unique=True)
    hidden_fields = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "product_archive_product_list_preference"
        ordering = ["user_id"]

    def __str__(self):
        return self.user_id


class ProductArchiveProductListView(TimeStampedModel):
    key = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=40)
    column_keys = models.JSONField(default=None, blank=True, null=True)
    hidden_column_keys = models.JSONField(default=list, blank=True)
    detail_field_keys = models.JSONField(default=None, blank=True, null=True)
    hidden_detail_field_keys = models.JSONField(default=list, blank=True)
    revision = models.PositiveBigIntegerField(default=1)
    hidden = models.BooleanField(default=False)
    deleted = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_product_list_view"
        ordering = ["id"]


class ProductArchiveBomPriceChange(TimeStampedModel):
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="bom_price_changes",
    )
    previous_price = models.DecimalField(max_digits=20, decimal_places=2)
    current_price = models.DecimalField(max_digits=20, decimal_places=2)
    delta_amount = models.DecimalField(max_digits=20, decimal_places=2)
    changed_by = models.CharField(max_length=128, blank=True)
    changed_by_name = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_bom_price_change"
        ordering = ["-id"]
        indexes = [
            models.Index(
                fields=["product", "-id"],
                name="idx_pa_bom_price_product_id",
            ),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.previous_price}>{self.current_price}"


class ProductArchiveBomPriceChangeNote(TimeStampedModel):
    change = models.ForeignKey(
        ProductArchiveBomPriceChange,
        db_column="change_id",
        on_delete=models.CASCADE,
        related_name="notes",
    )
    content = models.TextField(max_length=1000)
    created_by = models.CharField(max_length=128, blank=True)
    created_by_name = models.CharField(max_length=128, blank=True)

    class Meta:
        db_table = "product_archive_bom_price_change_note"
        ordering = ["-id"]
        indexes = [
            models.Index(
                fields=["change", "-id"],
                name="idx_pa_bom_price_note_change",
            ),
        ]

    def __str__(self):
        return f"{self.change_id}:{self.pk}"


class ProductArchiveBomPriceReadState(TimeStampedModel):
    product = models.ForeignKey(
        ProductArchiveProduct,
        db_column="product_id",
        on_delete=models.CASCADE,
        related_name="bom_price_read_states",
    )
    user_id = models.CharField(max_length=128)
    last_read_change = models.ForeignKey(
        ProductArchiveBomPriceChange,
        db_column="last_read_change_id",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="read_states",
    )
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "product_archive_bom_price_read_state"
        ordering = ["product_id", "user_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "user_id"],
                name="uq_pa_bom_price_read_user",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user_id", "product"],
                name="idx_pa_bom_price_read_user",
            ),
        ]

    def __str__(self):
        return f"{self.product_id}:{self.user_id}:{self.last_read_change_id or '-'}"
