from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0012_taskitem_sort_order"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="assignee_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="assignee_user_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="due_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
