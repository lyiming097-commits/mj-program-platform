from django.db import migrations, models


LEGACY_ROLE_CODES = ("requester", "executor")


def remove_legacy_roles(apps, schema_editor):
    permission_rule = apps.get_model("dev_management_api", "AppPermissionRule")
    revision_model = apps.get_model("dev_management_api", "AppConfigurationRevision")
    deleted, _details = permission_rule.objects.filter(
        permission_code__in=LEGACY_ROLE_CODES,
    ).delete()
    if deleted:
        revision, _created = revision_model.objects.get_or_create(
            key="permissions",
            defaults={"revision": 1},
        )
        revision.revision += 1
        revision.save(update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0031_version_attachment_expired_snapshots")]

    operations = [
        migrations.RunPython(remove_legacy_roles, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="apppermissionrule",
            name="permission_code",
            field=models.CharField(
                choices=[
                    ("admin", "总管理"),
                    ("project_admin", "项目管理"),
                ],
                max_length=64,
            ),
        ),
    ]
