import hashlib

from django.db import migrations, models


def populate_category_name_hash(apps, schema_editor):
    TaskCategory = apps.get_model("task_management_api", "TaskCategory")
    for category in TaskCategory.objects.all().only("id", "name").iterator():
        TaskCategory.objects.filter(pk=category.pk).update(
            name_hash=hashlib.sha256(str(category.name or "").encode("utf-8")).hexdigest(),
        )


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0031_dingtalk_department_directory")]

    operations = [
        migrations.AddField(
            model_name="taskcategory",
            name="name_hash",
            field=models.CharField(default="", editable=False, max_length=64),
        ),
        migrations.RunPython(populate_category_name_hash, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_cat_company_root",
        ),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_cat_dept_root",
        ),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_cat_person_root",
        ),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_cat_custom_root",
        ),
        migrations.RemoveConstraint(
            model_name="taskcategory",
            name="uniq_task_category_sibling_name",
        ),
        migrations.AlterField(
            model_name="taskcategory",
            name="name",
            field=models.TextField(),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    parent__isnull=True,
                    is_active=True,
                    tree_scope="company",
                    tree_view__isnull=True,
                ),
                fields=("name_hash",),
                name="uniq_task_cat_company_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    parent__isnull=True,
                    is_active=True,
                    tree_scope="department",
                    tree_view__isnull=True,
                ),
                fields=("tree_department", "name_hash"),
                name="uniq_task_cat_dept_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    parent__isnull=True,
                    is_active=True,
                    tree_scope="person",
                    tree_view__isnull=True,
                ),
                fields=("tree_user_id", "name_hash"),
                name="uniq_task_cat_person_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(parent__isnull=True, is_active=True, tree_view__isnull=False),
                fields=("tree_view", "name_hash"),
                name="uniq_task_cat_custom_root",
            ),
        ),
        migrations.AddConstraint(
            model_name="taskcategory",
            constraint=models.UniqueConstraint(
                condition=models.Q(parent__isnull=False, is_active=True),
                fields=("parent", "name_hash"),
                name="uniq_task_category_sibling_name",
            ),
        ),
    ]
