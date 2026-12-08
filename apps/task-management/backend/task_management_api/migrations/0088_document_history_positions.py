from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0087_task_acceptance")]
    operations = [migrations.AlterField(
        model_name="taskhistorylog", name="node_id",
        field=models.CharField(max_length=255, blank=True, default=""),
    )]
