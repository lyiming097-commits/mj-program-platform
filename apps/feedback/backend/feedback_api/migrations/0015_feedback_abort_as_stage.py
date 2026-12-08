from django.db import migrations, models


OLD_TO_NEW_LABELS = {
    "工单审查": "任务确认",
    "任务处理": "任务进行",
    "中止放弃": "终止放弃",
}
NEW_TO_OLD_LABELS = {value: key for key, value in OLD_TO_NEW_LABELS.items()}


def _rewrite_history_labels(feedback_history, label_map):
    updates = []
    for entry in feedback_history.objects.all().iterator(chunk_size=500):
        changed = False
        for field_name in ("before_values", "after_values"):
            values = dict(getattr(entry, field_name) or {})
            current_label = values.get("workflowStateLabel")
            next_label = label_map.get(current_label)
            if next_label:
                values["workflowStateLabel"] = next_label
                setattr(entry, field_name, values)
                changed = True
        if changed:
            updates.append(entry)
        if len(updates) >= 500:
            feedback_history.objects.bulk_update(updates, ["before_values", "after_values"])
            updates.clear()
    if updates:
        feedback_history.objects.bulk_update(updates, ["before_values", "after_values"])


def make_abort_a_stage(apps, schema_editor):
    feedback_item = apps.get_model("feedback_api", "FeedbackItem")
    feedback_history = apps.get_model("feedback_api", "FeedbackHistory")
    feedback_item.objects.filter(workflow_status="aborted").update(workflow_stage="aborted")
    _rewrite_history_labels(feedback_history, OLD_TO_NEW_LABELS)


def restore_legacy_abort_status(apps, schema_editor):
    feedback_item = apps.get_model("feedback_api", "FeedbackItem")
    feedback_history = apps.get_model("feedback_api", "FeedbackHistory")
    feedback_item.objects.filter(workflow_stage="aborted").update(
        workflow_stage="review",
        workflow_status="aborted",
    )
    _rewrite_history_labels(feedback_history, NEW_TO_OLD_LABELS)


class Migration(migrations.Migration):

    dependencies = [
        ("feedback_api", "0014_remove_feedbackitem_task_category"),
    ]

    operations = [
        migrations.AlterField(
            model_name="feedbackitem",
            name="workflow_stage",
            field=models.CharField(
                choices=[
                    ("review", "任务确认"),
                    ("processing", "任务进行"),
                    ("completed", "任务办结"),
                    ("archived", "确认归档"),
                    ("aborted", "终止放弃"),
                ],
                db_index=True,
                default="review",
                max_length=24,
            ),
        ),
        migrations.AlterField(
            model_name="feedbackitem",
            name="workflow_status",
            field=models.CharField(
                choices=[("active", "进行中"), ("aborted", "终止放弃")],
                db_index=True,
                default="active",
                max_length=16,
            ),
        ),
        migrations.RunPython(make_abort_a_stage, restore_legacy_abort_status),
    ]
