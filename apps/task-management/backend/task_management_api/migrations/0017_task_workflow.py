import django.db.models.deletion
from django.db import migrations, models


def mark_existing_tasks_as_processing(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    TaskItem.objects.using(schema_editor.connection.alias).update(
        workflow_stage="processing",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0016_tasktreenode"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="workflow_stage",
            field=models.CharField(
                choices=[
                    ("pending_confirmation", "待确认"),
                    ("processing", "进行中"),
                    ("completion_pending", "完成待确认"),
                    ("completed", "已完成"),
                    ("terminated", "已终止"),
                ],
                db_index=True,
                default="pending_confirmation",
                max_length=32,
            ),
        ),
        migrations.CreateModel(
            name="TaskProcessRecord",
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
                    "action",
                    models.CharField(
                        choices=[
                            ("created", "发起任务"),
                            ("accepted", "确认接收"),
                            ("progress", "登记处理"),
                            ("completed", "提交完成"),
                            ("returned", "退回处理"),
                            ("archived", "确认完成"),
                            ("abort_requested", "申请放弃"),
                            ("abort_approved", "同意终止"),
                            ("abort_rejected", "拒绝终止"),
                            ("aborted_by_creator", "直接终止"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "from_stage",
                    models.CharField(
                        choices=[
                            ("pending_confirmation", "待确认"),
                            ("processing", "进行中"),
                            ("completion_pending", "完成待确认"),
                            ("completed", "已完成"),
                            ("terminated", "已终止"),
                        ],
                        max_length=32,
                    ),
                ),
                (
                    "to_stage",
                    models.CharField(
                        choices=[
                            ("pending_confirmation", "待确认"),
                            ("processing", "进行中"),
                            ("completion_pending", "完成待确认"),
                            ("completed", "已完成"),
                            ("terminated", "已终止"),
                        ],
                        max_length=32,
                    ),
                ),
                ("content_html", models.TextField(blank=True, default="")),
                ("content_text", models.TextField(blank=True, default="")),
                ("user_id", models.CharField(blank=True, default="", max_length=64)),
                ("user_name", models.CharField(blank=True, default="", max_length=255)),
                ("actor_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("actor_name", models.CharField(blank=True, default="", max_length=255)),
                ("task_version", models.PositiveIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="process_records",
                        to="task_management_api.taskitem",
                    ),
                ),
            ],
            options={
                "db_table": "task_process_records",
                "ordering": ["-created_at", "-id"],
                "indexes": [
                    models.Index(
                        fields=["task", "created_at"],
                        name="idx_task_process_task_time",
                    ),
                    models.Index(
                        fields=["action"],
                        name="idx_task_process_action",
                    ),
                ],
            },
        ),
        migrations.AddField(
            model_name="taskitem",
            name="pending_abandon_record",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to="task_management_api.taskprocessrecord",
            ),
        ),
        migrations.RunPython(
            mark_existing_tasks_as_processing,
            migrations.RunPython.noop,
        ),
    ]
