from django.db import migrations
from django.utils import timezone


def restart_pending_retention(apps, schema_editor):
    version_attachment = apps.get_model("dev_management_api", "VersionAttachment")
    version_attachment.objects.filter(
        retention_deleted_at__isnull=False,
    ).update(retention_deleted_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0029_version_branch_names_per_source")]

    operations = [
        migrations.RunPython(restart_pending_retention, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="appgeneralconfiguration",
            name="chk_dev_attach_grace_days",
        ),
        migrations.RemoveField(
            model_name="appgeneralconfiguration",
            name="version_attachment_soft_delete_days",
        ),
    ]
