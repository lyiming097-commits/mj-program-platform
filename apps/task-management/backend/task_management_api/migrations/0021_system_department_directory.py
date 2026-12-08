from django.db import migrations, models
from django.db.models import Count
from django.db.migrations.exceptions import IrreversibleError


def ensure_legacy_name_constraints_can_be_restored(apps, schema_editor):
    """Allow reversal only when the old active-name constraints are safe."""

    TaskDepartment = apps.get_model("task_management_api", "TaskDepartment")
    database = schema_editor.connection.alias
    has_duplicate = (
        TaskDepartment.objects.using(database)
        .filter(is_active=True)
        .order_by()
        .values("parent_id", "name")
        .annotate(row_count=Count("id"))
        .filter(row_count__gt=1)
        .exists()
    )
    if has_duplicate:
        raise IrreversibleError(
            "Cannot reverse system department directory migration while active "
            "historical and system departments share a sibling name."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("task_management_api", "0020_merge_task_completion_dates"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskdepartment",
            name="directory_source",
            field=models.CharField(
                choices=[("system", "系统架构"), ("legacy", "历史部门")],
                default="legacy",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="taskdepartment",
            name="is_selectable",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="taskdepartment",
            name="system_department_id",
            field=models.UUIDField(blank=True, null=True, unique=True),
        ),
        migrations.RemoveConstraint(
            model_name="taskdepartment",
            name="uniq_task_department_root_name",
        ),
        migrations.RemoveConstraint(
            model_name="taskdepartment",
            name="uniq_task_department_sibling_name",
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("is_active", True),
                    ("is_selectable", True),
                    ("parent__isnull", True),
                ),
                fields=("name",),
                name="uniq_task_department_root_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("is_active", True),
                    ("is_selectable", True),
                    ("parent__isnull", False),
                ),
                fields=("parent", "name"),
                name="uniq_task_department_sibling_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("is_selectable", False))
                    | models.Q(
                        ("directory_source", "system"),
                        ("is_active", True),
                        ("system_department_id__isnull", False),
                    )
                ),
                name="task_dept_selectable_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        ("directory_source", "system"),
                        ("system_department_id__isnull", False),
                    )
                    | models.Q(
                        ("directory_source", "legacy"),
                        ("system_department_id__isnull", True),
                    )
                ),
                name="task_dept_source_identity",
            ),
        ),
        migrations.AddIndex(
            model_name="taskdepartment",
            index=models.Index(
                fields=["directory_source", "is_selectable"],
                name="idx_task_dept_directory",
            ),
        ),
        migrations.CreateModel(
            name="TaskDepartmentDirectoryState",
            fields=[
                (
                    "state_id",
                    models.PositiveSmallIntegerField(
                        default=1,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("system_revision", models.PositiveBigIntegerField(default=0)),
                ("org_revision", models.PositiveBigIntegerField(default=0)),
                ("synced_at", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "task_department_directory_state"},
        ),
        # Run first during reversal. Empty/safe databases can roll back for
        # migration testing, while real duplicate historical/system names
        # fail before any schema operation is undone.
        migrations.RunPython(
            migrations.RunPython.noop,
            ensure_legacy_name_constraints_can_be_restored,
        ),
    ]
