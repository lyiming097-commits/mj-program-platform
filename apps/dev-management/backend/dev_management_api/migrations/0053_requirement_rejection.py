from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0052_project_stage_planned_due_manual")]

    operations = [
        migrations.AddField(
            model_name="developmentrequirement",
            name="rejection_reason",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.RemoveConstraint(
            model_name="developmentrequirement",
            name="chk_dev_req_stage",
        ),
        migrations.AlterField(
            model_name="developmentrequirement",
            name="stage",
            field=models.CharField(
                choices=[(stage, stage) for stage in (
                    "待审核", "未排期", "排期中", "开发中", "暂停", "已完成", "已归档", "已驳回",
                )],
                default="未排期",
                max_length=32,
            ),
        ),
        migrations.AddConstraint(
            model_name="developmentrequirement",
            constraint=models.CheckConstraint(
                condition=models.Q(stage__in=(
                    "待审核", "未排期", "排期中", "开发中", "暂停", "已完成", "已归档", "已驳回",
                )),
                name="chk_dev_req_stage",
            ),
        ),
    ]
