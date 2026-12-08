from django.db import models
from .models import Record


class ImportedSnapshot(Record):
    kind = models.CharField(max_length=32)
    source_key = models.CharField(max_length=255)
    source_revision = models.PositiveBigIntegerField()
    content_signature = models.CharField(max_length=128)
    payload = models.JSONField()

    class Meta(Record.Meta):
        db_table = "imported_snapshots"
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "source_key", "source_revision"],
                name="import_snapshot_unique",
            )
        ]
