from django.db import migrations


def remove_inherited_relations(apps, schema_editor):
    ProjectRequirement = apps.get_model("dev_management_api", "ProjectRequirement")
    VersionRequirement = apps.get_model("dev_management_api", "VersionRequirement")

    ProjectRequirement.objects.filter(is_manual=False, is_conversion=False).delete()
    VersionRequirement.objects.filter(is_manual=False).delete()


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0033_requirement_catalog_scopes")]

    operations = [
        migrations.RunPython(remove_inherited_relations, migrations.RunPython.noop),
        migrations.RemoveField(model_name="projectrequirement", name="is_inherited"),
        migrations.RemoveField(model_name="projectrequirement", name="is_manual"),
        migrations.RemoveField(model_name="versionrequirement", name="is_inherited"),
        migrations.RemoveField(model_name="versionrequirement", name="is_manual"),
    ]
