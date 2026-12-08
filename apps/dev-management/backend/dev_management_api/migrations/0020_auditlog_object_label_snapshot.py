from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0019_remove_example_models"),
    ]

    operations = [
        migrations.AddField(
            model_name="auditlog",
            name="object_label_snapshot",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
