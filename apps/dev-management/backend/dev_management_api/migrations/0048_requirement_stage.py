from django.db import migrations, models


STAGES = (
    "待审核",
    "未排期",
    "排期中",
    "开发中",
    "暂停",
    "已完成",
    "已归档",
)


def normalize_requirement_stages(apps, schema_editor):
    Requirement = apps.get_model("dev_management_api", "DevelopmentRequirement")
    manager = Requirement._base_manager
    manager.filter(status="待评审").update(status="未排期")
    manager.filter(status="暂缓").update(status="暂停")
    manager.exclude(status__in=STAGES).update(status="未排期")


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0047_alter_developmentrequirement_status")]

    operations = [
        migrations.RunPython(normalize_requirement_stages, migrations.RunPython.noop),
        migrations.RemoveIndex(
            model_name="developmentrequirement",
            name="idx_dev_req_status",
        ),
        migrations.RenameField(
            model_name="developmentrequirement",
            old_name="status",
            new_name="stage",
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="stage",
            field=models.CharField(
                choices=[(value, value) for value in STAGES],
                default="未排期",
                max_length=32,
            ),
        ),
        migrations.AddIndex(
            model_name="developmentrequirement",
            index=models.Index(fields=["stage"], name="idx_dev_req_stage"),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=models.Q(stage__in=STAGES),
                name="chk_dev_req_stage",
            ),
        ),
    ]
