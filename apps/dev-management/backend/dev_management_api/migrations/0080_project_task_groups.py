import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0079_normalize_version_label_prefix")]

    operations = [
        migrations.CreateModel(
            name="ProjectTaskGroup",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=128)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("project_stage", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="task_groups", to="dev_management_api.projectstage")),
            ],
            options={"db_table": "dev_project_task_groups", "ordering": ["sort_order", "id"]},
        ),
        migrations.AddField(model_name="projecttask", name="task_group",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="tasks", to="dev_management_api.projecttaskgroup")),
        migrations.AddConstraint(model_name="projecttaskgroup",
            constraint=models.UniqueConstraint(fields=("project_stage", "name"), name="uniq_dev_task_group_name")),
    ]
