from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0017_project_participants"),
    ]

    operations = [
        migrations.AddField(
            model_name="auditlog",
            name="detail_version",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
