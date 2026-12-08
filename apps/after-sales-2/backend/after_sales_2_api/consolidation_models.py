"""Internal migration provenance. Not exposed as editable business records."""
from django.db import models


class ConsolidationRun(models.Model):
    source_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    report = models.JSONField(default=dict)

    class Meta:
        db_table = "consolidation_runs"


class ConsolidationMapping(models.Model):
    source_app = models.CharField(max_length=32, default="after-sales")
    source_table = models.CharField(max_length=64)
    source_id = models.PositiveBigIntegerField()
    target_id = models.PositiveBigIntegerField()
    source_hash = models.CharField(max_length=64)
    target_hash = models.CharField(max_length=64)
    source_row = models.JSONField()  # Unmodified audit/review snapshots and source IDs.
    run = models.ForeignKey(ConsolidationRun, on_delete=models.PROTECT)

    class Meta:
        db_table = "consolidation_mappings"
        constraints = [models.UniqueConstraint(
            fields=["source_app", "source_table", "source_id"], name="uniq_consolidation_source",
        )]
        indexes = [models.Index(fields=["source_table", "target_id"], name="idx_consolidation_target")]


class ConsolidationArchive(models.Model):
    source_table = models.CharField(max_length=64)
    source_id = models.PositiveBigIntegerField()
    row = models.JSONField()
    run = models.ForeignKey(ConsolidationRun, on_delete=models.PROTECT)

    class Meta:
        db_table = "consolidation_archives"
        constraints = [models.UniqueConstraint(fields=["source_table", "source_id"], name="uniq_consolidation_archive")]
