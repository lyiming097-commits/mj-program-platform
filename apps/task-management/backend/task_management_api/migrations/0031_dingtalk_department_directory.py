from django.db import migrations, models


def prepare_legacy_departments(apps, schema_editor):
    Department = apps.get_model("task_management_api", "TaskDepartment")
    Department.objects.filter(directory_source="system").update(
        directory_source="legacy",
        is_selectable=False,
    )


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0030_todo_timeline_fixed_view")]

    operations = [
        migrations.AddField(
            model_name="taskdepartment",
            name="auth_department_id",
            field=models.BigIntegerField(blank=True, null=True, unique=True),
        ),
        migrations.RemoveConstraint(
            model_name="taskdepartment",
            name="task_dept_selectable_valid",
        ),
        migrations.RemoveConstraint(
            model_name="taskdepartment",
            name="task_dept_source_identity",
        ),
        migrations.RunPython(
            prepare_legacy_departments,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="taskdepartment",
            name="system_department_id",
        ),
        migrations.AlterField(
            model_name="taskdepartment",
            name="directory_source",
            field=models.CharField(
                choices=[("dingtalk", "钉钉组织架构"), ("legacy", "历史部门")],
                default="legacy",
                max_length=16,
            ),
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(is_selectable=False)
                    | models.Q(
                        is_active=True,
                        directory_source="dingtalk",
                        auth_department_id__isnull=False,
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
                        directory_source="dingtalk",
                        auth_department_id__isnull=False,
                    )
                    | models.Q(
                        directory_source="legacy",
                        auth_department_id__isnull=True,
                    )
                ),
                name="task_dept_source_identity",
            ),
        ),
        migrations.RemoveField(
            model_name="taskdepartmentdirectorystate",
            name="system_revision",
        ),
        migrations.DeleteModel(name="TaskDepartmentExcludedMember"),
        migrations.DeleteModel(name="TaskDepartmentSource"),
    ]
