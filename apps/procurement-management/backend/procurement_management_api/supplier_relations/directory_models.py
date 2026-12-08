from django.db import models

from ..shared.models import Record, ref


class SupplierRegion(models.Model):
    prefix = models.CharField(max_length=32, primary_key=True)
    label = models.CharField(max_length=128)
    last_sequence = models.PositiveBigIntegerField(default=0)


class SupplierDirectoryBatch(Record):
    digest = models.CharField(max_length=64, unique=True)
    files = models.JSONField(default=dict)
    summary = models.JSONField(default=dict)
    changes = models.JSONField(default=dict)
    reverted_at = models.DateTimeField(null=True)


class SupplierDirectorySource(Record):
    supplier = ref("Supplier", related_name="directory_sources")
    batch = ref("SupplierDirectoryBatch", related_name="sources")
    company_subject_id = models.CharField(max_length=128, blank=True, default="")
    namespace = models.CharField(max_length=32)
    original_code = models.CharField(max_length=64, db_index=True)
    original_name = models.CharField(max_length=255)
    source_line = models.PositiveIntegerField(default=0)
    source_path = models.TextField(blank=True, default="")

    class Meta(Record.Meta):
        constraints = [
            models.UniqueConstraint(fields=["company_subject_id", "namespace", "original_code"],
                                    name="supplier_directory_source_unique"),
        ]
