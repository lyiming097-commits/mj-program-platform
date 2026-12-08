import django.db.models.deletion
from django.db import migrations, models


def backfill_tree_namespaces(apps, schema_editor):
    TaskCategory = apps.get_model("task_management_api", "TaskCategory")
    TaskItem = apps.get_model("task_management_api", "TaskItem")
    database = schema_editor.connection.alias

    TaskCategory.objects.using(database).all().update(
        tree_scope="company",
        tree_department_id=None,
        tree_user_id="",
    )

    rows = list(
        TaskItem.objects.using(database).all().values(
            "id",
            "parent_id",
            "category_id",
            "origin_scope",
            "origin_department_id",
            "origin_user_id",
        )
    )
    by_id = {int(row["id"]): row for row in rows}
    neighbours = {task_id: set() for task_id in by_id}
    for task_id, row in by_id.items():
        parent_id = row["parent_id"]
        if parent_id is None or int(parent_id) not in by_id:
            continue
        parent_id = int(parent_id)
        neighbours[task_id].add(parent_id)
        neighbours[parent_id].add(task_id)

    visited = set()
    for seed_id in sorted(by_id):
        if seed_id in visited:
            continue
        component = []
        stack = [seed_id]
        while stack:
            task_id = stack.pop()
            if task_id in visited:
                continue
            visited.add(task_id)
            component.append(task_id)
            stack.extend(neighbours[task_id] - visited)

        component_rows = [by_id[task_id] for task_id in component]
        if any(row["category_id"] is not None for row in component_rows):
            tree_scope = "company"
            tree_department_id = None
            tree_user_id = ""
        else:
            roots = [
                row
                for row in component_rows
                if row["parent_id"] is None or int(row["parent_id"]) not in by_id
            ]
            # A valid task tree has one root. Imported cyclic data has none;
            # company is the conservative namespace because it remains visible
            # only to task administrators until the data is repaired.
            root = min(roots, key=lambda row: int(row["id"])) if roots else None
            if (
                root
                and root["origin_scope"] == "department"
                and root["origin_department_id"] is not None
            ):
                tree_scope = "department"
                tree_department_id = int(root["origin_department_id"])
                tree_user_id = ""
            elif root and root["origin_scope"] == "person" and root["origin_user_id"]:
                tree_scope = "person"
                tree_department_id = None
                tree_user_id = str(root["origin_user_id"])
            else:
                tree_scope = "company"
                tree_department_id = None
                tree_user_id = ""

        TaskItem.objects.using(database).filter(pk__in=component).update(
            tree_scope=tree_scope,
            tree_department_id=tree_department_id,
            tree_user_id=tree_user_id,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0010_taskcategorypermission_taskcategory_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskcategory",
            name="tree_department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="task_categories",
                to="task_management_api.taskdepartment",
            ),
        ),
        migrations.AddField(
            model_name="taskcategory",
            name="tree_scope",
            field=models.CharField(
                choices=[("company", "公司"), ("department", "部门"), ("person", "个人")],
                default="company",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="taskcategory",
            name="tree_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="tree_department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="tree_tasks",
                to="task_management_api.taskdepartment",
            ),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="tree_scope",
            field=models.CharField(
                choices=[("company", "公司"), ("department", "部门"), ("person", "个人")],
                default="company",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="taskitem",
            name="tree_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.RunPython(backfill_tree_namespaces, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_category_root_name",
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    is_active=True,
                    parent__isnull=True,
                    tree_scope="company",
                ),
                fields=("name",),
                name="uniq_task_cat_company_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    is_active=True,
                    parent__isnull=True,
                    tree_scope="department",
                ),
                fields=("tree_department", "name"),
                name="uniq_task_cat_dept_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    is_active=True,
                    parent__isnull=True,
                    tree_scope="person",
                ),
                fields=("tree_user_id", "name"),
                name="uniq_task_cat_person_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        tree_department__isnull=True,
                        tree_scope="company",
                        tree_user_id="",
                    )
                    | models.Q(
                        tree_department__isnull=False,
                        tree_scope="department",
                        tree_user_id="",
                    )
                    | (
                        models.Q(tree_department__isnull=True, tree_scope="person")
                        & ~models.Q(tree_user_id="")
                    )
                ),
                name="valid_task_category_tree_scope",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskitem",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        tree_department__isnull=True,
                        tree_scope="company",
                        tree_user_id="",
                    )
                    | models.Q(
                        tree_department__isnull=False,
                        tree_scope="department",
                        tree_user_id="",
                    )
                    | (
                        models.Q(tree_department__isnull=True, tree_scope="person")
                        & ~models.Q(tree_user_id="")
                    )
                ),
                name="valid_task_item_tree_scope",
            ),
        ),
        migrations.AddIndex(
            model_name="taskcategory",
            index=models.Index(
                fields=["tree_scope", "tree_department", "is_active"],
                name="idx_task_cat_tree_dept",
            ),
        ),
        migrations.AddIndex(
            model_name="taskcategory",
            index=models.Index(
                fields=["tree_scope", "tree_user_id", "is_active"],
                name="idx_task_cat_tree_user",
            ),
        ),
        migrations.AddIndex(
            model_name="taskitem",
            index=models.Index(
                fields=["tree_scope", "tree_department", "is_deleted"],
                name="idx_task_tree_dept",
            ),
        ),
        migrations.AddIndex(
            model_name="taskitem",
            index=models.Index(
                fields=["tree_scope", "tree_user_id", "is_deleted"],
                name="idx_task_tree_user",
            ),
        ),
    ]
