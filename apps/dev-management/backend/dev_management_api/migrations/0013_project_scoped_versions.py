from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0012_version_branch_project"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_main_scope",
        ),
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="uniq_dev_active_branch_name",
        ),
        migrations.RemoveIndex(
            model_name="versionbranch",
            name="idx_dev_version_branch_product",
        ),
        migrations.RemoveIndex(
            model_name="versionbranch",
            name="idx_dev_ver_branch_scope",
        ),
        migrations.RemoveField(model_name="versionbranch", name="catalog_camp_name"),
        migrations.RemoveField(model_name="versionbranch", name="catalog_company_name"),
        migrations.RemoveField(model_name="versionbranch", name="product_external_id"),
        migrations.RemoveField(model_name="versionbranch", name="product_name_snapshot"),
        migrations.RemoveField(model_name="versionbranch", name="product_scope_key"),
        migrations.DeleteModel(name="VersionProject"),
        migrations.AddIndex(
            model_name="versionbranch",
            index=models.Index(fields=["project", "status"], name="idx_dev_ver_branch_project"),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(
                fields=("project",),
                condition=models.Q(branch_type="main", project__isnull=False, status="active"),
                name="uniq_dev_active_main_project",
            ),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.UniqueConstraint(
                fields=("project", "name"),
                condition=models.Q(project__isnull=False, status="active"),
                name="uniq_dev_active_project_branch",
            ),
        ),
    ]
