"""Cut over at deployment day without rewriting recorded history or tasks."""
from copy import deepcopy
from datetime import date

from django.db import migrations
from django.utils import timezone


def initialize_daily(apps, schema_editor):
    alias = schema_editor.connection.alias
    Version = apps.get_model("task_management_api", "TaskTodoTimelineVersion")
    Cursor = apps.get_model("task_management_api", "TaskTodoTimelineCursor")
    Category = apps.get_model("task_management_api", "TaskTodoCategory")
    Assignment = apps.get_model("task_management_api", "TaskTodoCategoryAssignment")
    Task = apps.get_model("task_management_api", "TaskItem")
    today = timezone.localdate()
    owners = set(Version.objects.using(alias).values_list("owner_user_id", flat=True))
    owners.update(Category.objects.using(alias).values_list("owner_user_id", flat=True))
    owners.update(Task.objects.using(alias).exclude(personal_work_owner_id="").values_list("personal_work_owner_id", flat=True))
    for owner in sorted(filter(None, owners)):
        if Cursor.objects.using(alias).filter(owner_user_id=owner).exists():
            continue
        versions = Version.objects.using(alias).filter(owner_user_id=owner, is_archived=False)
        if not versions.exists():
            categories = list(Category.objects.using(alias).filter(owner_user_id=owner, is_deleted=False))
            ids = [row.pk for row in categories]
            Version.objects.using(alias).create(owner_user_id=owner, effective_date=date.min, version=0,
                categories=[{"id": str(row.pk), "name": row.name, "sortOrder": row.sort_order,
                    "parentId": str(row.parent_id or ""), "parentTaskId": str(row.parent_task_id or "")}
                    for row in categories],
                assignments={str(task): str(category) for task, category in Assignment.objects.using(alias)
                    .filter(owner_user_id=owner, category_id__in=ids).values_list("task_id", "category_id")})
        previous = versions.filter(effective_date__lte=today).order_by("-effective_date").first()
        if not versions.filter(effective_date=today).exists():
            Version.objects.using(alias).create(owner_user_id=owner, effective_date=today, date_only=True,
                categories=deepcopy(previous.categories) if previous else [],
                assignments=deepcopy(previous.assignments) if previous else {},
                task_placements=deepcopy(previous.task_placements) if previous else {},
                version=previous.version if previous else 0)
        versions.filter(effective_date__gte=today).update(date_only=True)
        Cursor.objects.using(alias).create(owner_user_id=owner, started_on=today, rolled_through=today)


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0055_independent_daily_timeline")]
    operations = [migrations.RunPython(initialize_daily, migrations.RunPython.noop)]
