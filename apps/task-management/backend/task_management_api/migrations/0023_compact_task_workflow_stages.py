from django.db import migrations, models


def compact_workflow_stages(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")

    # Terminal tasks must never be revived by a stale termination-request
    # pointer left by an older deployment.
    TaskItem.objects.filter(
        workflow_stage__in=["completed", "terminated"],
    ).update(
        pending_action="",
        pending_abandon_record_id=None,
    )

    # A live termination request wins over the former underlying stage.
    TaskItem.objects.exclude(
        workflow_stage__in=["completed", "terminated"],
    ).filter(
        pending_abandon_record_id__isnull=False,
    ).update(
        workflow_stage="pending_confirmation",
        pending_action="terminate",
    )

    # The former completion-only review stage becomes the shared review stage.
    TaskItem.objects.filter(
        workflow_stage="completion_pending",
        pending_action="",
    ).update(
        workflow_stage="pending_confirmation",
        pending_action="complete",
    )

    # The former initial acceptance stage is no longer persisted. Whether an
    # active task is "待开始" is derived from start_date at read time.
    TaskItem.objects.filter(
        workflow_stage="pending_confirmation",
        pending_action="",
    ).update(workflow_stage="processing")


def expand_workflow_stages(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    TaskItem.objects.filter(
        workflow_stage="pending_confirmation",
        pending_action="complete",
    ).update(workflow_stage="completion_pending")
    TaskItem.objects.filter(
        workflow_stage="pending_confirmation",
        pending_action="terminate",
    ).update(workflow_stage="processing")
    TaskItem.objects.update(pending_action="")


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0022_alter_taskprocessrecord_action"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="pending_action",
            field=models.CharField(
                blank=True,
                choices=[("complete", "完成确认"), ("terminate", "终止确认")],
                default="",
                max_length=16,
            ),
        ),
        migrations.RunPython(compact_workflow_stages, expand_workflow_stages),
        migrations.AlterField(
            model_name="taskitem",
            name="workflow_stage",
            field=models.CharField(
                choices=[
                    ("processing", "进行中"),
                    ("pending_confirmation", "待确认"),
                    ("completed", "已完成"),
                    ("terminated", "已终止"),
                ],
                db_index=True,
                default="processing",
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="taskprocessrecord",
            name="from_stage",
            field=models.CharField(
                choices=[
                    ("processing", "进行中"),
                    ("pending_confirmation", "待确认"),
                    ("completion_pending", "完成待确认（历史）"),
                    ("completed", "已完成"),
                    ("terminated", "已终止"),
                ],
                max_length=32,
            ),
        ),
        migrations.AlterField(
            model_name="taskprocessrecord",
            name="to_stage",
            field=models.CharField(
                choices=[
                    ("processing", "进行中"),
                    ("pending_confirmation", "待确认"),
                    ("completion_pending", "完成待确认（历史）"),
                    ("completed", "已完成"),
                    ("terminated", "已终止"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="taskitem",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        workflow_stage="pending_confirmation",
                        pending_action__in=["complete", "terminate"],
                    )
                    | (
                        ~models.Q(workflow_stage="pending_confirmation")
                        & models.Q(pending_action="")
                    )
                ),
                name="valid_task_pending_action",
            ),
        ),
    ]
