from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0070_software_product_archive_links")]
    operations = [
        migrations.AddField(
            model_name="requirementorigin", name="statistics_excluded_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="requirementorigin", name="statistics_excluded_by_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
