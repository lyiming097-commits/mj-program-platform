from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0084_attendance_effective_month")]
    operations = [
        migrations.AddField(
            model_name="crmattendancegroupmonthsetting",
            name="group_id_snapshot",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
