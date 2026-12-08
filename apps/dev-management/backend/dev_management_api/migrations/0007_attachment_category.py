from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0006_versionlog_author_name_snapshot_versionlog_status")]

    operations = [
        migrations.AddField(
            model_name="attachment",
            name="category",
            field=models.CharField(default="general", max_length=64),
        ),
    ]
