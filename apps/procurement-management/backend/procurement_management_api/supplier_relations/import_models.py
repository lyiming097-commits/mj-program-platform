"""Historical imports are reference records, never execution or catalog facts."""
from django.db import models
from django.db.models import Q

from ..shared.models import LedgerRecord, amount, ref


class SupplierImportBatch(LedgerRecord):
    file_name = models.CharField(max_length=255)
    file_digest = models.CharField(max_length=64)
    statistics = models.JSONField(default=dict)
    undone_at = models.DateTimeField(null=True)
    undone_by_user_id = models.CharField(max_length=64, blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_import_batches"


class SupplierImportProfile(LedgerRecord):
    supplier = ref("Supplier", null=True, related_name="import_profiles")
    name = models.CharField(max_length=150)
    name_key = models.CharField(max_length=150)
    contact = models.CharField(max_length=2000, blank=True, default="")
    phone = models.CharField(max_length=2000, blank=True, default="")
    buyer = models.CharField(max_length=2000, blank=True, default="")
    settlement = models.CharField(max_length=2000, blank=True, default="")
    account_period = models.CharField(max_length=2000, blank=True, default="")
    payment_method = models.CharField(max_length=2000, blank=True, default="")
    note = models.TextField(blank=True, default="")
    active = models.BooleanField(default=True)

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_import_profiles"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["name_key"], name="supplier_import_shared_name_unique"),
            models.UniqueConstraint(fields=["supplier"], condition=Q(supplier__isnull=False), name="supplier_import_shared_supplier_unique"),
        ]


class SupplierImportRecord(LedgerRecord):
    profile = ref("SupplierImportProfile", related_name="records")
    batch = ref("SupplierImportBatch", related_name="records")
    source_line = models.PositiveIntegerField()
    kind = models.CharField(max_length=32)
    record_date = models.DateField()
    number = models.CharField(max_length=2000)
    number_key = models.CharField(max_length=2000)
    content = models.TextField()
    amount = amount(null=True)
    status = models.CharField(max_length=2000, blank=True, default="")
    buyer = models.CharField(max_length=2000, blank=True, default="")
    note = models.TextField(blank=True, default="")
    active = models.BooleanField(default=True)

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_import_records"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "profile", "kind", "number_key"], condition=Q(active=True), name="supplier_import_record_source_unique"),
        ]


class SupplierImportProfileChange(LedgerRecord):
    batch = ref("SupplierImportBatch", related_name="profile_changes")
    profile = ref("SupplierImportProfile", related_name="import_changes")
    before = models.JSONField(null=True)
    after = models.JSONField()

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_import_profile_changes"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["batch", "profile"], name="supplier_import_change_unique"),
        ]
