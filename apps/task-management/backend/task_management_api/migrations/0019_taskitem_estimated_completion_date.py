from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0018_task_history_log"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="estimated_completion_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
