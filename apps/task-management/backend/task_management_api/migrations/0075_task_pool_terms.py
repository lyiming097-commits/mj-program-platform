from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0074_task_reminders")]

    operations = [
        migrations.AddField(
            model_name="taskpoolstate",
            name="task_terms",
            field=models.JSONField(default=dict),
        ),
    ]
