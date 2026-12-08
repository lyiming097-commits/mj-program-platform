from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0083_department_usage_scope")]
    operations = [
        migrations.RemoveConstraint("taskdepartment", "task_dept_selectable_valid"),
        migrations.RemoveConstraint("taskdepartment", "task_dept_source_identity"),
        migrations.AlterField("taskdepartment", "directory_source", models.CharField(
            choices=[("dingtalk", "钉钉组织架构"), ("custom", "自定义部门"), ("legacy", "历史部门")],
            default="legacy", max_length=16)),
        migrations.AddConstraint("taskdepartment", models.CheckConstraint(
            condition=(models.Q(is_selectable=False)
                       | models.Q(is_active=True, directory_source="custom", auth_department_id__isnull=True)
                       | models.Q(is_active=True, directory_source="dingtalk", auth_department_id__isnull=False)),
            name="task_dept_selectable_valid")),
        migrations.AddConstraint("taskdepartment", models.CheckConstraint(
            condition=(models.Q(directory_source="dingtalk", auth_department_id__isnull=False)
                       | models.Q(directory_source__in=["legacy", "custom"], auth_department_id__isnull=True)),
            name="task_dept_source_identity")),
    ]
