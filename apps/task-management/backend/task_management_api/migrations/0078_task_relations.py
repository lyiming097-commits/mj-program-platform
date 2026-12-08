import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0077_external_task_foundation")]

    operations = [
        migrations.CreateModel(
            name="TaskRelation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.PositiveBigIntegerField(default=1)),
                ("is_deleted", models.BooleanField(default=False)),
                ("created_by_user_id", models.CharField(max_length=64)),
                ("created_actor_user_id", models.CharField(max_length=64)),
                ("updated_by_user_id", models.CharField(max_length=64)),
                ("updated_actor_user_id", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("left_task", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                    related_name="relations_as_left", to="task_management_api.taskitem")),
                ("right_task", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                    related_name="relations_as_right", to="task_management_api.taskitem")),
            ],
            options={"db_table": "task_relations", "constraints": [
                models.UniqueConstraint(fields=("left_task", "right_task"), name="uniq_task_relation_pair"),
                models.CheckConstraint(condition=models.Q(("left_task__lt", models.F("right_task"))),
                    name="ordered_task_relation_pair"),
            ]},
        ),
    ]
