from django.db import migrations


SYSTEM_VIEWS = (
    ("personal", "个人工作"),
    ("others", "他人交办"),
    ("department", "部门任务"),
    ("company", "公司任务"),
)


def update_fixed_views(apps, schema_editor):
    TaskUserView = apps.get_model("task_management_api", "TaskUserView")
    TaskUserViewPreference = apps.get_model("task_management_api", "TaskUserViewPreference")
    database = schema_editor.connection.alias

    owner_ids = set(
        TaskUserView.objects.using(database).values_list("owner_user_id", flat=True).distinct()
    )
    owner_ids.update(
        TaskUserViewPreference.objects.using(database).values_list("user_id", flat=True).distinct()
    )

    for owner_id in owner_ids:
        existing = {
            row.key: row
            for row in TaskUserView.objects.using(database).filter(
                owner_user_id=owner_id,
                key__in=[key for key, _name in SYSTEM_VIEWS],
            )
        }
        for sort_order, (key, name) in enumerate(SYSTEM_VIEWS):
            row = existing.get(key)
            if row is None:
                TaskUserView.objects.using(database).create(
                    owner_user_id=owner_id,
                    key=key,
                    name=name,
                    sort_order=sort_order,
                )
                continue
            row.name = name
            row.sort_order = sort_order
            row.is_deleted = False
            row.save(using=database, update_fields=["name", "sort_order", "is_deleted"])

        custom_views = list(
            TaskUserView.objects.using(database).filter(
                owner_user_id=owner_id,
                key="",
                is_deleted=False,
            ).order_by("sort_order", "id")
        )
        for offset, row in enumerate(custom_views, start=len(SYSTEM_VIEWS)):
            if row.sort_order != offset:
                row.sort_order = offset
                row.save(using=database, update_fields=["sort_order"])

        shared_preferences = list(
            TaskUserViewPreference.objects.using(database).filter(
                user_id=owner_id,
                view__is_deleted=False,
            ).order_by("sort_order", "id")
        )
        preference_start = len(SYSTEM_VIEWS) + len(custom_views)
        for offset, preference in enumerate(shared_preferences, start=preference_start):
            if preference.sort_order != offset:
                preference.sort_order = offset
                preference.save(using=database, update_fields=["sort_order"])


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0028_task_completion_confirmation"),
    ]

    operations = [
        migrations.RunPython(update_fixed_views, migrations.RunPython.noop),
    ]
