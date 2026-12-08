from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0046_requirement_development_year")]

    operations = [
        migrations.AlterField(
            model_name="developmentrequirement",
            name="status",
            field=models.CharField(
                choices=[
                    ("待审核", "待审核"),
                    ("待评审", "待评审"),
                    ("排期中", "排期中"),
                    ("暂缓", "暂缓"),
                    ("开发中", "开发中"),
                    ("已完成", "已完成"),
                    ("已归档", "已归档"),
                ],
                default="待评审",
                max_length=32,
            ),
        ),
    ]
