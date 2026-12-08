from django.db import migrations, models


def remove_legacy_permission_rules(apps, schema_editor):
    AppPermissionRule = apps.get_model("dev_management_api", "AppPermissionRule")
    AppPermissionRule.objects.exclude(permission_code="admin").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("dev_management_api", "0014_customproductcatalog_customproductcatalogproject_and_more"),
    ]

    operations = [
        migrations.RunPython(remove_legacy_permission_rules, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="apppermissionrule",
            name="permission_code",
            field=models.CharField(
                choices=[
                    ("admin", "总管理员"),
                    ("project_admin", "项目管理员"),
                    ("requester", "需求方"),
                    ("executor", "个人执行者"),
                ],
                max_length=64,
            ),
        ),
    ]
