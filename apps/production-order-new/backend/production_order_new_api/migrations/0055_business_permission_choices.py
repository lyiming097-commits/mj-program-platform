from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("production_order_new_api", "0054_order_centric_execution")]

    operations = [
        migrations.AlterField(
            model_name="apppermissionrule",
            name="permission",
            field=models.CharField(choices=[("admin", "管理员权限"), ("handler", "商务人员"), ("sales", "销售人员")], max_length=16),
        ),
    ]
