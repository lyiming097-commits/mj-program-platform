import django.db.models.deletion
from django.db import migrations, models


SNAPSHOT_FIELDS = (
    "original_name_snapshot",
    "content_type_snapshot",
    "size_bytes_snapshot",
    "category_snapshot",
    "uploaded_at_snapshot",
)


def backfill_attachment_snapshots(apps, schema_editor):
    version_attachment = apps.get_model("dev_management_api", "VersionAttachment")
    pending = []
    queryset = version_attachment.objects.select_related("attachment").filter(
        attachment__isnull=False,
    )
    for link in queryset.iterator(chunk_size=500):
        attachment = link.attachment
        link.original_name_snapshot = attachment.original_name
        link.content_type_snapshot = attachment.content_type
        link.size_bytes_snapshot = attachment.size_bytes
        link.category_snapshot = attachment.category
        link.uploaded_at_snapshot = attachment.uploaded_at
        pending.append(link)
        if len(pending) >= 500:
            version_attachment.objects.bulk_update(pending, SNAPSHOT_FIELDS, batch_size=500)
            pending = []
    if pending:
        version_attachment.objects.bulk_update(pending, SNAPSHOT_FIELDS, batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0030_fixed_version_attachment_retention_days")]

    operations = [
        migrations.AlterField(
            model_name="versionattachment",
            name="attachment",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="version_links",
                to="dev_management_api.attachment",
            ),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="original_name_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="content_type_snapshot",
            field=models.CharField(blank=True, default="application/octet-stream", max_length=128),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="size_bytes_snapshot",
            field=models.PositiveBigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="category_snapshot",
            field=models.CharField(blank=True, default="general", max_length=64),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="uploaded_at_snapshot",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="versionattachment",
            name="retention_purged_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(backfill_attachment_snapshots, migrations.RunPython.noop),
        migrations.RemoveIndex(
            model_name="versionattachment",
            name="idx_dev_ver_attach_retention",
        ),
        migrations.AddIndex(
            model_name="versionattachment",
            index=models.Index(
                fields=["retention_deleted_at", "retention_purged_at"],
                name="idx_dev_ver_attach_cleanup",
            ),
        ),
    ]
