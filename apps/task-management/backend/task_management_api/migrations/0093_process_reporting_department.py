from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0092_task_archival_state")]

    operations = [
        migrations.AddField(
            model_name="taskprocessrecord",
            name="reporting_department_id",
            field=models.CharField(max_length=64, null=True, default=None, editable=False),
        ),
    ]
