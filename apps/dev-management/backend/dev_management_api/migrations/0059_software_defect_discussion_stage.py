from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0058_task_completion_statuses"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="softwaredefect",
            name="chk_dev_defect_stage",
        ),
        migrations.AlterField(
            model_name="softwaredefect",
            name="stage",
            field=models.CharField(
                choices=[(value, value) for value in (
                    "未排期", "排期中", "待讨论", "开发中", "暂停", "已完成",
                )],
                default="未排期",
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="softwaredefect",
            constraint=models.CheckConstraint(
                condition=models.Q(stage__in=(
                    "未排期", "排期中", "待讨论", "开发中", "暂停", "已完成",
                )),
                name="chk_dev_defect_stage",
            ),
        ),
    ]
