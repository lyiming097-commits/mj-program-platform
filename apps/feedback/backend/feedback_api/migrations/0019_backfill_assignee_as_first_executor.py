from django.db import migrations


MAX_EXECUTOR_COUNT = 50


def backfill_assignee_as_first_executor(apps, schema_editor):
    FeedbackItem = apps.get_model("feedback_api", "FeedbackItem")
    for item in FeedbackItem.objects.all().iterator():
        assignee_user_id = str(item.assignee_user_id or "").strip()
        if not assignee_user_id:
            continue
        executor_users = [{
            "userId": assignee_user_id,
            "name": str(item.assignee_name or assignee_user_id).strip() or assignee_user_id,
            "avatarUrl": str(item.assignee_avatar_url or "").strip(),
        }]
        seen_user_ids = {assignee_user_id}
        raw_executor_users = item.executor_users if isinstance(item.executor_users, list) else []
        for raw_executor in raw_executor_users:
            if not isinstance(raw_executor, dict):
                continue
            user_id = str(raw_executor.get("userId") or "").strip()
            if not user_id or user_id in seen_user_ids:
                continue
            seen_user_ids.add(user_id)
            executor_users.append({
                "userId": user_id,
                "name": str(raw_executor.get("name") or user_id).strip() or user_id,
                "avatarUrl": str(raw_executor.get("avatarUrl") or "").strip(),
            })
            if len(executor_users) >= MAX_EXECUTOR_COUNT:
                break
        if item.executor_users != executor_users:
            item.executor_users = executor_users
            item.save(update_fields=["executor_users"])


class Migration(migrations.Migration):

    dependencies = [
        ("feedback_api", "0018_feedbackitem_executor_users"),
    ]

    operations = [
        migrations.RunPython(backfill_assignee_as_first_executor, migrations.RunPython.noop),
    ]
