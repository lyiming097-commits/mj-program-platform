from django.db import models

BASE_BOM_WORKSHOP_PROCESS_OPTIONS = ("钣金下料", "钣金折弯", "钣金五金", "钣金焊接", "钣金喷塑", "木工", "装配")

class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

class ProductArchiveProduct(TimeStampedModel):
    """Local product reference; master product data remains in product-archive."""
    name = models.CharField(max_length=255, blank=True)
    model = models.CharField(max_length=255, blank=True)
    product_domain = models.CharField(max_length=255, blank=True, db_index=True)
    kingdee_code = models.CharField(max_length=128, blank=True)
    payload = models.JSONField(default=dict)
    source_revision = models.CharField(max_length=128, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "mm_bom_product_reference"
        ordering = ["id"]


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
        db_table = "mm_bom_base_bom_material"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["deleted_at", "id"], name="idx_mm_bom_deleted_id"),
            models.Index(fields=["created_at"], name="idx_mm_bom_created"),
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
        db_table = "mm_bom_standard_bom"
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
        db_table = "mm_bom_standard_bom_node"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["bom", "parent", "sort_order"], name="idx_mm_std_bom_node_tree"),
            models.Index(fields=["material"], name="idx_mm_std_bom_node_material"),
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
        db_table = "mm_bom_product_bom_combination"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["product", "sort_order"], name="idx_mm_bom_combo_product_order"),
            models.Index(fields=["product", "bom_group", "sort_order"], name="idx_mm_bom_combo_group_order"),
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
        db_table = "mm_bom_product_bom_combination_item"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["combination", "material"],
                name="uq_mm_bom_combo_material",
            ),
        ]
        indexes = [
            models.Index(fields=["combination", "sort_order"], name="idx_mm_bom_combo_item_order"),
            models.Index(fields=["material"], name="idx_mm_bom_combo_item_material"),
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
        db_table = "mm_bom_bom_group"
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
        db_table = "mm_bom_bom_permission"
        ordering = ["key"]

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
        db_table = "mm_bom_history"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.target_type}:{self.target_id}:{self.action}"


class BomMigrationState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    digest = models.CharField(max_length=64)
    manifest = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'mm_bom_migration_state'
