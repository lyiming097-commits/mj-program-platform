import django.db.models.deletion
from django.db import migrations, models


def copy_legacy_assignees(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    TaskAssignee = apps.get_model("task_management_api", "TaskAssignee")
    pending = []
    for task in TaskItem.objects.exclude(assignee_user_id="").iterator(chunk_size=1000):
        pending.append(TaskAssignee(
            task_id=task.pk,
            user_id=task.assignee_user_id,
            user_name=task.assignee_user_name or task.assignee_user_id,
            sort_order=0,
        ))
        if len(pending) >= 1000:
            TaskAssignee.objects.bulk_create(pending, ignore_conflicts=True)
            pending = []
    if pending:
        TaskAssignee.objects.bulk_create(pending, ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0014_task_details_and_attachments"),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskAssignee",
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
                ("user_id", models.CharField(max_length=64)),
                (
                    "user_name",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="assignees",
                        to="task_management_api.taskitem",
                    ),
                ),
            ],
            options={
                "db_table": "task_assignees",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["user_id"],
                        name="idx_task_assignee_user",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("task", "user_id"),
                        name="uniq_task_assignee",
                    ),
                ],
            },
        ),
        migrations.RunPython(copy_legacy_assignees, migrations.RunPython.noop),
    ]
