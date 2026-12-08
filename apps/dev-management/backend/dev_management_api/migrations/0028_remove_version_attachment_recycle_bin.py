from datetime import timedelta

from django.db import migrations, models
from django.db.models import F, Q
from django.utils import timezone


def normalize_pending_deletions(apps, schema_editor):
    configuration_model = apps.get_model("dev_management_api", "AppGeneralConfiguration")
    version_model = apps.get_model("dev_management_api", "VersionLog")
    link_model = apps.get_model("dev_management_api", "VersionAttachment")

    configuration = configuration_model.objects.filter(pk=1).first()
    enabled = bool(configuration and configuration.version_attachment_retention_enabled)
    retained_count = int(configuration.retained_version_count if configuration else 50)
    delay_days = int(configuration.version_attachment_soft_delete_days if configuration else 30)
    now = timezone.now()

    previously_pending_ids = list(
        link_model.objects.filter(
            Q(retention_deleted_at__isnull=False)
            | Q(retention_purge_requested_at__isnull=False)
        ).values_list("id", flat=True)
    )
    ranked_version_ids = list(
        version_model.objects.filter(
            deleted_at__isnull=True,
            attachment_links__isnull=False,
            attachment_links__attachment__deleted_at__isnull=True,
        )
        .order_by(
            F("release_date").desc(nulls_last=True),
            F("created_at").desc(),
            F("id").desc(),
        )
        .values_list("id", flat=True)
        .distinct()
    )
    retained_ids = set(
        ranked_version_ids[:retained_count] if enabled else ranked_version_ids
    )

    restorable_ids = list(
        link_model.objects.filter(
            attachment__deleted_at__isnull=True,
            version_log__deleted_at__isnull=True,
            version_log_id__in=retained_ids,
        ).values_list("id", flat=True)
    )
    link_model.objects.filter(pk__in=restorable_ids).update(
        retention_deleted_at=None,
        retention_purge_requested_at=None,
    )

    immediate_cleanup_ids = set(previously_pending_ids) - set(restorable_ids)
    if immediate_cleanup_ids:
        link_model.objects.filter(pk__in=immediate_cleanup_ids).update(
            retention_deleted_at=now - timedelta(days=delay_days),
        )

    link_model.objects.filter(
        attachment__deleted_at__isnull=True,
        retention_deleted_at__isnull=True,
    ).filter(
        Q(version_log__deleted_at__isnull=False)
        | ~Q(version_log_id__in=retained_ids)
    ).update(retention_deleted_at=now)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0027_version_attachment_retention")]

    operations = [
        migrations.RunPython(normalize_pending_deletions, migrations.RunPython.noop),
        migrations.RemoveIndex(
            model_name="versionattachment",
            name="idx_dev_ver_attach_purge",
        ),
        migrations.RemoveField(
            model_name="versionattachment",
            name="retention_purge_requested_at",
        ),
        migrations.AddIndex(
            model_name="versionattachment",
            index=models.Index(
                fields=["retention_deleted_at"],
                name="idx_dev_ver_attach_retention",
            ),
        ),
    ]
