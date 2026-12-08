from django.db import models
import uuid


class AppPermissionRule(models.Model):
    PERMISSION_ADMIN = "admin"
    PERMISSION_MAINTAIN = "maintain"
    PERMISSION_VIEW = "view"
    SCOPE_DEPARTMENT = "department"
    SCOPE_DEPARTMENT_WITH_SUB = "departmentSub"
    SCOPE_EMPLOYEE = "employee"
    SCOPE_EXCLUDED_EMPLOYEE = "excludedEmployee"

    PERMISSION_CHOICES = [
        (PERMISSION_ADMIN, "管理员权限"),
        (PERMISSION_MAINTAIN, "维护权限"),
        (PERMISSION_VIEW, "只读权限"),
    ]
    SCOPE_CHOICES = [
        (SCOPE_DEPARTMENT, "部门"),
        (SCOPE_DEPARTMENT_WITH_SUB, "部门及下级"),
        (SCOPE_EMPLOYEE, "成员"),
        (SCOPE_EXCLUDED_EMPLOYEE, "排除成员"),
    ]

    permission = models.CharField(max_length=16, choices=PERMISSION_CHOICES)
    scope_type = models.CharField(max_length=16, choices=SCOPE_CHOICES)
    target_id = models.CharField(max_length=64)
    target_name = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_permission_rules"
        ordering = ["permission", "scope_type", "sort_order", "target_name", "target_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["permission", "scope_type", "target_id"],
                name="uniq_app_perm_rule",
            ),
        ]
        indexes = [
            models.Index(fields=["permission", "scope_type"], name="idx_app_perm_scope"),
        ]


class AppConfigurationRevision(models.Model):
    key = models.CharField(max_length=64, unique=True)
    revision = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_configuration_revisions"
        ordering = ["key"]


class AppExampleRecord(models.Model):
    searchable_choice = models.CharField(max_length=64)
    single_choice = models.CharField(max_length=64)
    search_text = models.CharField(max_length=255)
    date_field = models.DateField(null=True, blank=True)
    multi_choices = models.JSONField(default=list, blank=True)
    created_by = models.CharField(max_length=64, blank=True, default="")
    deleted_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "app_example_records"
        ordering = ["id"]
        indexes = [
            models.Index(fields=["searchable_choice"], name="idx_app_ex_search"),
            models.Index(fields=["single_choice"], name="idx_app_ex_single"),
            models.Index(fields=["deleted_at"], name="idx_app_ex_deleted"),
        ]


class AppExampleHistory(models.Model):
    ACTION_UPDATE = "update"
    ACTION_DELETE = "delete"
    ACTION_RESTORE = "restore"

    ACTION_CHOICES = [
        (ACTION_UPDATE, "编辑"),
        (ACTION_DELETE, "删除"),
        (ACTION_RESTORE, "恢复"),
    ]

    record = models.ForeignKey(
        AppExampleRecord,
        null=True,
        blank=True,
        related_name="history_entries",
        on_delete=models.SET_NULL,
    )
    record_display = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    actor = models.CharField(max_length=128, blank=True, default="")
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "app_example_history"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["action"], name="idx_app_hist_action"),
            models.Index(fields=["record", "created_at"], name="idx_app_hist_record"),
        ]


class CatalogRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.PositiveBigIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.CharField(max_length=128, blank=True)
    created_by_name = models.CharField(max_length=128, blank=True)
    updated_by = models.CharField(max_length=128, blank=True)
    updated_by_name = models.CharField(max_length=128, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        abstract = True


class Material(CatalogRecord):
    material_code = models.CharField(max_length=128, unique=True)
    drawing_number = models.CharField(max_length=128, blank=True)
    material_name = models.CharField(max_length=255, db_index=True)
    material_spec = models.CharField(max_length=500, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    material_category = models.CharField(max_length=64, blank=True, db_index=True)
    supply_type = models.CharField(max_length=64, blank=True)
    material_status = models.CharField(max_length=16, default="启用")
    workshop_process = models.JSONField(default=list, blank=True)
    new_material_code = models.CharField(max_length=128, blank=True)
    material_full_name = models.CharField(max_length=255, blank=True)
    material_short_name = models.CharField(max_length=255, blank=True)
    material_material = models.CharField(max_length=255, blank=True)
    subject_level_one = models.CharField(max_length=128, blank=True)
    subject_level_two = models.CharField(max_length=128, blank=True)
    subject_level_three = models.CharField(max_length=128, blank=True)
    net_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    gross_weight = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    timed_work_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    timed_work_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    piece_work_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    piece_work_price = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    part_cycle_days = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    processing_time_hours = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    drawing_confirmed = models.BooleanField(default=False)
    drawing_confirmed_at = models.DateTimeField(null=True, blank=True)
    drawing_confirmed_by = models.CharField(max_length=128, blank=True)
    drawing_confirmed_by_name = models.CharField(max_length=128, blank=True)
    workshop_sample_confirmed = models.BooleanField(default=False)
    workshop_sample_confirmed_at = models.DateTimeField(null=True, blank=True)
    workshop_sample_confirmed_by = models.CharField(max_length=128, blank=True)
    workshop_sample_confirmed_by_name = models.CharField(max_length=128, blank=True)
    remark = models.TextField(blank=True)

    class Meta:
        db_table = "mm_materials"
        ordering = ["-created_at", "id"]


class Bom(CatalogRecord):
    code = models.CharField(max_length=128, unique=True)
    name = models.CharField(max_length=255, db_index=True)
    model = models.CharField(max_length=255, blank=True)
    remark = models.TextField(blank=True)

    class Meta:
        db_table = "mm_boms"
        ordering = ["name", "id"]


class BomNode(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    bom = models.ForeignKey(Bom, related_name="nodes", on_delete=models.CASCADE)
    parent = models.ForeignKey("self", related_name="children", null=True, blank=True, on_delete=models.CASCADE)
    material = models.ForeignKey(Material, related_name="bom_nodes", on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=20, decimal_places=6, default=1)
    node_type = models.CharField(max_length=32, default="part")
    sort_order = models.PositiveIntegerField(default=0)
    remark = models.TextField(blank=True)
    attributes = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "mm_bom_nodes"
        ordering = ["sort_order", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="mm_node_quantity_positive")]


class CatalogSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    revision = models.PositiveBigIntegerField(default=1)
    dictionaries = models.JSONField(default=dict)

    class Meta:
        db_table = "mm_settings"


class CatalogHistory(models.Model):
    kind = models.CharField(max_length=24)
    record_id = models.CharField(max_length=64)
    action = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=128, blank=True)
    actor_name = models.CharField(max_length=128, blank=True)
    effective_user_id = models.CharField(max_length=128, blank=True)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mm_history"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["kind", "record_id", "created_at"], name="mm_history_record")]


class InitialCatalogImport(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    digest = models.CharField(max_length=64, unique=True)
    counts = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "mm_initial_import"

# The migrated BOM domain owns independent tables and stable source identifiers.
from .bom.models import (ProductArchiveProduct, ProductArchiveBaseBomMaterial,
    ProductArchiveStandardBom, ProductArchiveStandardBomNode,
    ProductArchiveProductBomCombination, ProductArchiveProductBomCombinationItem,
    ProductArchiveBomGroup, ProductArchiveBomPermission, ProductArchiveHistory, BomMigrationState)
