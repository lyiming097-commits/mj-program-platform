from django.db import migrations, models


def rename_default_personal_view(apps, schema_editor):
    TaskUserView = apps.get_model("task_management_api", "TaskUserView")
    TaskUserView.objects.filter(key="personal", name="个人").update(name="视图1")


def restore_default_personal_view(apps, schema_editor):
    TaskUserView = apps.get_model("task_management_api", "TaskUserView")
    TaskUserView.objects.filter(key="personal", name="视图1").update(name="个人")


class Migration(migrations.Migration):
    dependencies = [
        ("task_management_api", "0024_taskuserview_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="taskuserview",
            name="root_name",
            field=models.CharField(default="总目录", max_length=80),
        ),
        migrations.RunPython(rename_default_personal_view, restore_default_personal_view),
    ]
