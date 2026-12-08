from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0028_remove_version_attachment_recycle_bin")]

    operations = [
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_sibling_branch_name",
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(
                fields=("base_version", "name"),
                condition=models.Q(
                    branch_type__in=("iterating", "frozen"),
                    status="active",
                    base_version__isnull=False,
                ),
                name="uniq_dev_active_source_branch_name",
            ),
        ),
    ]
