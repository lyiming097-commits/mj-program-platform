from zoneinfo import ZoneInfo

from django.db import migrations, models
from django.utils import timezone


def classify_completed_tasks(apps, schema_editor):
    Task = apps.get_model("dev_management_api", "ProjectTask")
    tasks = Task.objects.using(schema_editor.connection.alias).filter(
        status="完成", completed_at__isnull=False, due_date__isnull=False,
    ).only("id", "status", "completed_at", "due_date").order_by("id")
    beijing = ZoneInfo("Asia/Shanghai")
    batch = []
    for task in tasks.iterator(chunk_size=500):
        completed_at = task.completed_at
        if timezone.is_naive(completed_at):
            completed_at = timezone.make_aware(completed_at, beijing)
        completed_date = completed_at.astimezone(beijing).date()
        if completed_date == task.due_date:
            continue
        task.status = "提前完成" if completed_date < task.due_date else "延期完成"
        batch.append(task)
        if len(batch) == 500:
            Task.objects.using(schema_editor.connection.alias).bulk_update(batch, ["status"])
            batch = []
    if batch:
        Task.objects.using(schema_editor.connection.alias).bulk_update(batch, ["status"])


def restore_completed_status(apps, schema_editor):
    Task = apps.get_model("dev_management_api", "ProjectTask")
    Task.objects.using(schema_editor.connection.alias).filter(
        status__in=("提前完成", "延期完成"),
    ).update(status="完成")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0057_requirement_discussion_stage")]

    operations = [
        migrations.AlterField(
            model_name="projecttask", name="status",
            field=models.CharField(
                choices=[("未开始", "未开始"), ("进行中", "进行中"), ("完成", "完成"),
                         ("提前完成", "提前完成"), ("延期完成", "延期完成"),
                         ("待评审", "待评审"), ("阻塞", "阻塞")],
                default="未开始", max_length=16,
            ),
        ),
        migrations.RunPython(classify_completed_tasks, restore_completed_status),
    ]
