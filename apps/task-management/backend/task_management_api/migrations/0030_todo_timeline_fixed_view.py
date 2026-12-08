from django.db import migrations
from django.db.models import F


VIEW_KEY = "todo_timeline"
VIEW_NAME = "待办时间图"


def add_todo_timeline_view(apps, schema_editor):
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
        existing = TaskUserView.objects.using(database).filter(
            owner_user_id=owner_id,
            key=VIEW_KEY,
        ).first()
        if existing is not None and not existing.is_deleted:
            if existing.name != VIEW_NAME:
                existing.name = VIEW_NAME
                existing.save(using=database, update_fields=["name"])
            continue

        personal_order = TaskUserView.objects.using(database).filter(
            owner_user_id=owner_id,
            key="personal",
            is_deleted=False,
        ).values_list("sort_order", flat=True).first()
        insertion_order = (personal_order + 1) if personal_order is not None else 1

        owned_views = TaskUserView.objects.using(database).filter(
            owner_user_id=owner_id,
            is_deleted=False,
            sort_order__gte=insertion_order,
        )
        if existing is not None:
            owned_views = owned_views.exclude(pk=existing.pk)
        owned_views.update(sort_order=F("sort_order") + 1)
        TaskUserViewPreference.objects.using(database).filter(
            user_id=owner_id,
            sort_order__gte=insertion_order,
        ).update(sort_order=F("sort_order") + 1)

        if existing is None:
            TaskUserView.objects.using(database).create(
                owner_user_id=owner_id,
                key=VIEW_KEY,
                name=VIEW_NAME,
                sort_order=insertion_order,
            )
        else:
            existing.name = VIEW_NAME
            existing.sort_order = insertion_order
            existing.is_deleted = False
            existing.save(
                using=database,
                update_fields=["name", "sort_order", "is_deleted"],
            )


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0029_fixed_view_names_and_order"),
    ]

    operations = [
        migrations.RunPython(add_todo_timeline_view, migrations.RunPython.noop),
    ]
