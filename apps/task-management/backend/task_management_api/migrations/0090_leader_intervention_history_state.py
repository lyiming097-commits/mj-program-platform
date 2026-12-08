from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0089_task_deadline_workflow")]

    operations = [
        migrations.AlterField(
            model_name="taskprocessrecord",
            name=name,
            field=models.CharField(max_length=32, choices=[
                ("unassigned", "未分配"),
                ("pending_acceptance", "待接收"),
                ("not_started", "待开始"),
                ("processing", "进行中"),
                ("pending_confirmation", "待确认"),
                ("leader_intervention", "领导介入"),
                ("completion_pending", "完成待确认（历史）"),
                ("completed", "已完成"),
                ("terminated", "已终止"),
            ]),
        )
        for name in ("from_stage", "to_stage")
    ]
