from django.db import migrations


def restore_personal_work_name(apps, schema_editor):
    TaskUserView = apps.get_model("task_management_api", "TaskUserView")
    TaskUserView.objects.using(schema_editor.connection.alias).filter(
        key="personal",
    ).update(name="个人工作", root_name="个人工作")


class Migration(migrations.Migration):
    dependencies = [
        ("task_management_api", "0047_alter_taskdepartmenttreepermission_scope_type"),
    ]

    operations = [
        migrations.RunPython(restore_personal_work_name, migrations.RunPython.noop),
    ]
