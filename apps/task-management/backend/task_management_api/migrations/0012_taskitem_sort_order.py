from collections import defaultdict

from django.db import migrations, models


def _root_key(row):
    return (
        "root",
        row.tree_scope,
        row.tree_department_id,
        row.tree_user_id,
    )


def _task_container_key(task):
    if task.parent_id is not None:
        return ("task", int(task.parent_id))
    if task.category_id is not None:
        return ("category", int(task.category_id))
    return _root_key(task)


def _category_container_key(category):
    if category.parent_id is not None:
        return ("category", int(category.parent_id))
    return _root_key(category)


def backfill_task_sort_orders(apps, schema_editor):
    TaskCategory = apps.get_model("task_management_api", "TaskCategory")
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    database = schema_editor.connection.alias

    categories = list(
        TaskCategory.objects.using(database)
        .filter(is_active=True)
        .order_by("sort_order", "name", "id")
    )
    grouped_categories = defaultdict(list)
    for category in categories:
        grouped_categories[_category_container_key(category)].append(category)

    # This is the ordering TaskItem used before this migration. Grouping after
    # evaluating the ordered queryset preserves that order within each sibling
    # container and makes repeated backfills deterministic.
    tasks = list(
        TaskItem.objects.using(database)
        .all()
        .order_by("-updated_at", "-id")
    )
    grouped_tasks = defaultdict(list)
    for task in tasks:
        grouped_tasks[_task_container_key(task)].append(task)

    for key in set(grouped_categories) | set(grouped_tasks):
        next_order = 0
        for category in grouped_categories.get(key, ()):
            category.sort_order = next_order
            next_order += 1
        for task in grouped_tasks.get(key, ()):
            task.sort_order = next_order
            next_order += 1

    if categories:
        TaskCategory.objects.using(database).bulk_update(categories, ["sort_order"])
    if tasks:
        TaskItem.objects.using(database).bulk_update(tasks, ["sort_order"])


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0011_task_tree_namespaces"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskitem",
            name="sort_order",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.RunPython(backfill_task_sort_orders, migrations.RunPython.noop),
        migrations.AlterModelOptions(
            name="taskcategory",
            options={"ordering": ["sort_order", "id"]},
        ),
        migrations.AlterModelOptions(
            name="taskitem",
            options={"ordering": ["sort_order", "id"]},
        ),
    ]
