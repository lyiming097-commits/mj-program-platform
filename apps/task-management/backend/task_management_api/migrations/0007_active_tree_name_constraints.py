from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("task_management_api", "0006_task_tree_integrity"),
    ]

    operations = [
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
                fields=("name",),
                condition=models.Q(parent__isnull=True, is_active=True),
                name="uniq_task_department_root_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskdepartment",
            constraint=models.UniqueConstraint(
                fields=("parent", "name"),
                condition=models.Q(parent__isnull=False, is_active=True),
                name="uniq_task_department_sibling_name",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="tasktag",
            name="uniq_task_tag_root_name",
        ),
        migrations.RemoveConstraint(
            model_name="tasktag",
            name="uniq_task_tag_sibling_name",
        ),
        migrations.AddConstraint(
            model_name="tasktag",
            constraint=models.UniqueConstraint(
                fields=("name",),
                condition=models.Q(parent__isnull=True, is_active=True),
                name="uniq_task_tag_root_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="tasktag",
            constraint=models.UniqueConstraint(
                fields=("parent", "name"),
                condition=models.Q(parent__isnull=False, is_active=True),
                name="uniq_task_tag_sibling_name",
            ),
        ),
    ]
