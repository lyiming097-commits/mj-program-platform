from django.db import migrations, models


def merge_managers(apps, schema_editor):
    policy = apps.get_model("dev_management_api", "VersionMainPermissionPolicy")
    management = apps.get_model("dev_management_api", "VersionMainPermissionManagement")
    database = schema_editor.connection.alias
    managers = sorted({identity for row in policy.objects.using(database).all() for identity in row.managers})
    management.objects.using(database).create(key="default_mains", managers=managers)


def restore_managers(apps, schema_editor):
    policy = apps.get_model("dev_management_api", "VersionMainPermissionPolicy")
    management = apps.get_model("dev_management_api", "VersionMainPermissionManagement")
    database = schema_editor.connection.alias
    row = management.objects.using(database).filter(key="default_mains").first()
    policy.objects.using(database).update(managers=row.managers if row else [])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0063_version_main_permissions")]
    operations = [
        migrations.CreateModel(
            name="VersionMainPermissionManagement",
            fields=[
                ("key", models.CharField(default="default_mains", editable=False, max_length=16, primary_key=True, serialize=False)),
                ("managers", models.JSONField(default=list)),
                ("revision", models.PositiveBigIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"db_table": "dev_version_main_permission_management", "constraints": [models.CheckConstraint(condition=models.Q(key="default_mains"), name="chk_dev_main_management_key")]},
        ),
        migrations.RunPython(merge_managers, restore_managers),
        migrations.RemoveField(model_name="versionmainpermissionpolicy", name="managers"),
    ]
