from django.db import migrations


OLD_DEFAULT_GROUP_NAME = "默认模板"
NEW_DEFAULT_GROUP_NAME = "默认分组"


def rename_default_group(apps, schema_editor):
    template_model = apps.get_model("crm_api", "CrmAttendanceGroupTemplate")
    default_group = template_model.objects.filter(
        is_default=True,
        name=OLD_DEFAULT_GROUP_NAME,
    ).first()
    if default_group is None:
        return
    if template_model.objects.exclude(pk=default_group.pk).filter(name=NEW_DEFAULT_GROUP_NAME).exists():
        return
    template_model.objects.filter(pk=default_group.pk).update(name=NEW_DEFAULT_GROUP_NAME)


def restore_default_template_name(apps, schema_editor):
    template_model = apps.get_model("crm_api", "CrmAttendanceGroupTemplate")
    default_group = template_model.objects.filter(
        is_default=True,
        name=NEW_DEFAULT_GROUP_NAME,
    ).first()
    if default_group is None:
        return
    if template_model.objects.exclude(pk=default_group.pk).filter(name=OLD_DEFAULT_GROUP_NAME).exists():
        return
    template_model.objects.filter(pk=default_group.pk).update(name=OLD_DEFAULT_GROUP_NAME)


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0047_attendance_group_template_collection"),
    ]

    operations = [
        migrations.RunPython(rename_default_group, restore_default_template_name),
    ]
