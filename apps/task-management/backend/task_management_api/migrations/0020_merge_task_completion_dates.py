from django.db import migrations, models
from django.utils import timezone


def _created_local_date(created_at):
    if timezone.is_aware(created_at):
        return timezone.localtime(
            created_at,
            timezone.get_default_timezone(),
        ).date()
    return created_at.date()


def merge_task_dates(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    database = schema_editor.connection.alias
    pending = []
    for task in TaskItem.objects.using(database).all().iterator(chunk_size=1000):
        created_date = _created_local_date(task.created_at)
        task.start_date = created_date
        if task.estimated_completion_date is None:
            task.estimated_completion_date = task.due_date or created_date
        pending.append(task)
        if len(pending) >= 1000:
            TaskItem.objects.using(database).bulk_update(
                pending,
                ["start_date", "estimated_completion_date"],
            )
            pending = []
    if pending:
        TaskItem.objects.using(database).bulk_update(
            pending,
            ["start_date", "estimated_completion_date"],
        )


def restore_legacy_due_dates(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    database = schema_editor.connection.alias
    TaskItem.objects.using(database).filter(due_date__isnull=True).update(
        due_date=models.F("estimated_completion_date"),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0019_taskitem_estimated_completion_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="start_date",
            field=models.DateField(blank=True, default=timezone.localdate, null=True),
        ),
        migrations.RunPython(merge_task_dates, restore_legacy_due_dates),
        migrations.AlterField(
            model_name="taskitem",
            name="estimated_completion_date",
            field=models.DateField(blank=True, default=timezone.localdate, null=True),
        ),
        migrations.RemoveField(
            model_name="taskitem",
            name="due_date",
        ),
    ]
