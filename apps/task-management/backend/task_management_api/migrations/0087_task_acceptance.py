from django.db import migrations, models


def preserve_existing_acceptance(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    TaskItem.objects.using(schema_editor.connection.alias).filter(record_origin="local", is_task=True).update(
        acceptance_state="accepted")


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0086_task_mindmap_documents")]
    operations = [
        migrations.AddField(model_name="taskitem", name="acceptance_state", field=models.CharField(
            choices=[("pending_acceptance", "待接收"), ("accepted", "已接收")], default="pending_acceptance", editable=False, max_length=24)),
        migrations.AddField(model_name="taskitem", name="accepted_at", field=models.DateTimeField(blank=True, null=True, editable=False)),
        migrations.AddField(model_name="taskitem", name="accepted_by_user_id", field=models.CharField(blank=True, default="", editable=False, max_length=64)),
        migrations.AddField(model_name="taskitem", name="accepted_by_name", field=models.CharField(blank=True, default="", editable=False, max_length=255)),
        migrations.RunPython(preserve_existing_acceptance, migrations.RunPython.noop),
        migrations.AlterField(model_name="taskprocessrecord", name="from_stage", field=models.CharField(max_length=32,
            choices=[("unassigned", "未分配"), ("pending_acceptance", "待接收"), ("not_started", "待开始"),
                ("processing", "进行中"), ("pending_confirmation", "待确认"), ("completion_pending", "完成待确认（历史）"),
                ("completed", "已完成"), ("terminated", "已终止")])),
        migrations.AlterField(model_name="taskprocessrecord", name="to_stage", field=models.CharField(max_length=32,
            choices=[("unassigned", "未分配"), ("pending_acceptance", "待接收"), ("not_started", "待开始"),
                ("processing", "进行中"), ("pending_confirmation", "待确认"), ("completion_pending", "完成待确认（历史）"),
                ("completed", "已完成"), ("terminated", "已终止")])),
    ]
