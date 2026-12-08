from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("feedback_api", "0009_feedbackhistory"),
    ]

    operations = [
        migrations.AlterField(
            model_name="feedbackhistory",
            name="action",
            field=models.CharField(
                choices=[
                    ("create", "新增"),
                    ("update", "编辑"),
                    ("delete", "删除"),
                    ("restore", "恢复"),
                ],
                max_length=16,
            ),
        ),
    ]
