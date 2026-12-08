from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0017_task_workflow"),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskHistoryLog",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "target_type",
                    models.CharField(
                        choices=[("task", "任务"), ("category", "分类")],
                        max_length=16,
                    ),
                ),
                ("target_id", models.CharField(max_length=64)),
                ("target_name", models.CharField(blank=True, default="", max_length=255)),
                ("node_id", models.CharField(blank=True, default="", max_length=64)),
                ("action", models.CharField(max_length=64)),
                ("action_label", models.CharField(blank=True, default="", max_length=128)),
                ("summary", models.TextField(blank=True, default="")),
                ("details", models.JSONField(blank=True, default=dict)),
                ("actor_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("actor_name", models.CharField(blank=True, default="", max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "task_history_logs",
                "ordering": ["-created_at", "-id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(target_type__in=["task", "category"]),
                        name="valid_task_hist_target",
                    ),
                ],
                "indexes": [
                    models.Index(
                        fields=["target_type", "target_id", "-created_at"],
                        name="idx_task_hist_target",
                    ),
                    models.Index(
                        fields=["node_id", "-created_at"],
                        name="idx_task_hist_node",
                    ),
                ],
            },
        ),
    ]
