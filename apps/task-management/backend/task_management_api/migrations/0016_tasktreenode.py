import django.db.models.deletion
from django.db import migrations, models
from django.utils import timezone


MAX_TASK_TREE_DEPTH = 128


def _tree_namespace(item):
    return (
        str(item.tree_scope or ""),
        int(item.tree_department_id) if item.tree_department_id is not None else None,
        str(item.tree_user_id or ""),
    )


def _safe_parent_ids(tasks):
    """Return a deterministic legacy parent forest safe for TaskTreeNode.

    Legacy/imported rows were not protected by a database cycle constraint.
    Remove only invalid edges: cross-namespace links, cycles, and the edge that
    would make a path exceed the retained domain depth limit.
    """
    task_by_id = {int(task.pk): task for task in tasks}

    parent_by_task_id = {}
    for task_id, task in task_by_id.items():
        parent_id = int(task.parent_id) if task.parent_id is not None else None
        parent = task_by_id.get(parent_id) if parent_id is not None else None
        parent_by_task_id[task_id] = (
            parent_id
            if parent is not None and _tree_namespace(parent) == _tree_namespace(task)
            else None
        )

    for start_id in sorted(parent_by_task_id):
        while True:
            path = []
            path_index = {}
            current_id = start_id
            changed = False
            while current_id is not None:
                if current_id in path_index:
                    cycle = path[path_index[current_id]:]
                    parent_by_task_id[max(cycle)] = None
                    changed = True
                    break
                path_index[current_id] = len(path)
                path.append(current_id)
                if len(path) > MAX_TASK_TREE_DEPTH:
                    # Keep the first 128 nodes reachable from this descendant
                    # and promote the last allowed node to a root.
                    parent_by_task_id[path[MAX_TASK_TREE_DEPTH - 1]] = None
                    changed = True
                    break
                current_id = parent_by_task_id.get(current_id)
            if not changed:
                break

    return parent_by_task_id


def backfill_task_tree_nodes(apps, schema_editor):
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    TaskCategory = apps.get_model("task_management_api", "TaskCategory")
    TaskTreeNode = apps.get_model("task_management_api", "TaskTreeNode")
    database = schema_editor.connection.alias
    now = timezone.now()

    tasks = list(TaskItem.objects.using(database).all().order_by("id"))
    category_by_id = {
        int(category.pk): category
        for category in TaskCategory.objects.using(database).all()
    }
    TaskTreeNode.objects.using(database).bulk_create([
        TaskTreeNode(
            task_id=task.pk,
            category_id=(
                task.category_id
                if task.category_id is not None
                and (category := category_by_id.get(int(task.category_id))) is not None
                and _tree_namespace(category) == _tree_namespace(task)
                else None
            ),
            tree_scope=task.tree_scope,
            tree_department_id=task.tree_department_id,
            tree_user_id=task.tree_user_id,
            sort_order=task.sort_order,
            version=task.version,
            is_deleted=task.is_deleted,
            created_by=task.created_by_user_id,
            updated_by=task.actor_user_id or task.created_by_user_id,
            created_at=task.created_at or now,
            updated_at=task.updated_at or now,
        )
        for task in tasks
    ])

    node_by_task_id = {
        int(node.task_id): node
        for node in TaskTreeNode.objects.using(database).all()
    }
    safe_parent_ids = _safe_parent_ids(tasks)
    nodes_to_update = []
    for task in tasks:
        node = node_by_task_id.get(int(task.pk))
        if node is None:
            continue
        parent_task_id = safe_parent_ids.get(int(task.pk))
        parent_node = (
            node_by_task_id.get(parent_task_id)
            if parent_task_id is not None
            else None
        )
        node.parent_node_id = parent_node.pk if parent_node is not None else None
        # auto_now/auto_now_add are evaluated during bulk_create. Restore the
        # original audit timeline explicitly after the structural backfill.
        node.created_at = task.created_at or now
        node.updated_at = task.updated_at or now
        nodes_to_update.append(node)
    if nodes_to_update:
        TaskTreeNode.objects.using(database).bulk_update(
            nodes_to_update,
            ["parent_node", "created_at", "updated_at"],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0015_taskassignee"),
    ]

    operations = [
        migrations.CreateModel(
            name="TaskTreeNode",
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
                    "tree_scope",
                    models.CharField(
                        choices=[
                            ("company", "公司"),
                            ("department", "部门"),
                            ("person", "个人"),
                        ],
                        default="company",
                        max_length=16,
                    ),
                ),
                (
                    "tree_user_id",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("version", models.PositiveIntegerField(default=1)),
                ("is_deleted", models.BooleanField(default=False)),
                (
                    "created_by",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                (
                    "updated_by",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "category",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="task_nodes",
                        to="task_management_api.taskcategory",
                    ),
                ),
                (
                    "parent_node",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="child_nodes",
                        to="task_management_api.tasktreenode",
                    ),
                ),
                (
                    "task",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tree_nodes",
                        to="task_management_api.taskitem",
                    ),
                ),
                (
                    "tree_department",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="task_tree_nodes",
                        to="task_management_api.taskdepartment",
                    ),
                ),
            ],
            options={
                "db_table": "task_tree_nodes",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["task", "is_deleted"],
                        name="idx_task_node_task",
                    ),
                    models.Index(
                        fields=["parent_node", "is_deleted"],
                        name="idx_task_node_parent",
                    ),
                    models.Index(
                        fields=["category", "is_deleted"],
                        name="idx_task_node_category",
                    ),
                    models.Index(
                        fields=[
                            "tree_scope",
                            "tree_department",
                            "is_deleted",
                        ],
                        name="idx_task_node_tree_dept",
                    ),
                    models.Index(
                        fields=["tree_scope", "tree_user_id", "is_deleted"],
                        name="idx_task_node_tree_user",
                    ),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=(
                            models.Q(
                                tree_scope="company",
                                tree_department__isnull=True,
                                tree_user_id="",
                            )
                            | models.Q(
                                tree_scope="department",
                                tree_department__isnull=False,
                                tree_user_id="",
                            )
                            | (
                                models.Q(
                                    tree_scope="person",
                                    tree_department__isnull=True,
                                )
                                & ~models.Q(tree_user_id="")
                            )
                        ),
                        name="valid_task_tree_node_scope",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            backfill_task_tree_nodes,
            migrations.RunPython.noop,
        ),
    ]
