from django.db import models
from ..shared.models import Record, LedgerRecord, ref


class Ledger(Record):
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    subject_id = models.CharField(max_length=128)
    subject_snapshot = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "ledgers"


class Supplier(Record):
    external_supplier_id = models.CharField(max_length=128, blank=True, default="")
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    contact_name = models.CharField(max_length=100, blank=True, default="")
    contact_phone = models.CharField(max_length=100, blank=True, default="")
    address = models.TextField(blank=True, default="")
    tax_number = models.CharField(max_length=80, blank=True, default="")
    company_subject_id = models.CharField(max_length=128, blank=True, default="", db_default="", db_index=True)
    company_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    region_prefix = models.CharField(max_length=32, blank=True, default="", db_default="")
    directory_disabled = models.BooleanField(default=False, db_default=False)

    class Meta(Record.Meta):
        db_table = "suppliers"


class SupplierLedgerProfile(LedgerRecord):
    """One shared cooperation profile; ledger is legacy source provenance only."""
    ledger = ref("Ledger", null=True)
    supplier = ref("Supplier")
    cooperation_status = models.CharField(max_length=64, default="合作中")
    cooperation_status_key = models.CharField(max_length=100, default="supplier-status-1", blank=True)
    settlement_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_ledger_profiles"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["supplier"], name="supplier_shared_profile_unique"
            )
        ]


class ProductSeries(Record):
    source_category_id = models.PositiveBigIntegerField(null=True, unique=True)
    source_category_level = models.PositiveSmallIntegerField(null=True)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    default_purchaser_user_id = models.CharField(max_length=64, blank=True, default="")
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "product_series"


class CatalogProduct(Record):
    series = ref("ProductSeries", null=True)
    name = models.CharField(max_length=255)
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "catalog_products"


class Item(Record):
    origin = models.CharField(max_length=32, default="catalog")
    catalog_product = ref("CatalogProduct", null=True)
    series = ref("ProductSeries", null=True)
    external_item_id = models.CharField(max_length=128, blank=True, default="")
    source_product = models.OneToOneField(
        "procurement_management_api.ProductSyncBinding", null=True, on_delete=models.PROTECT, related_name="identity_item"
    )
    code = models.CharField(max_length=128, blank=True, default="")
    name = models.CharField(max_length=255)
    model = models.CharField(max_length=500, blank=True, default="")
    brand = models.CharField(max_length=100, blank=True, default="")
    specification = models.TextField(blank=True, default="")
    unit = models.CharField(max_length=32)
    kind = models.CharField(
        max_length=32,
        choices=[(x, x) for x in ["finished", "semi_finished", "material"]],
    )
    default_supply = models.CharField(
        max_length=16, choices=[(x, x) for x in ["buy", "make", "outsource", "pending"]]
    )
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "items"
        constraints = [
            models.UniqueConstraint(
                fields=["code", "unit"], condition=~models.Q(code=""), name="item_nonempty_code_unit_unique"
            ),
            models.CheckConstraint(condition=~models.Q(code="") | models.Q(source_product_id__isnull=False), name="item_blank_code_requires_product")
        ]
