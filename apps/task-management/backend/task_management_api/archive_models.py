"""Independent retained files for immutable personal archive snapshots."""
import uuid

from django.db import models


def archive_asset_upload_to(instance, filename):
    # Neither the original task ID nor its file location controls retention.
    return f"archive-assets/{instance.pk}/{uuid.uuid4().hex}"


class TaskArchiveAsset(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to=archive_asset_upload_to, max_length=500)
    original_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=127)
    size = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = "task_management_api"
        db_table = "task_archive_assets"
