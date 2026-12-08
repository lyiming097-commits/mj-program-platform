import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0048_rename_default_attendance_group"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmattendancegroupsetting",
            name="attendance_group",
            field=models.ForeignKey(
                blank=True,
                db_column="attendance_group_id",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="attendance_settings",
                to="crm_api.crmattendancegrouptemplate",
            ),
        ),
    ]
