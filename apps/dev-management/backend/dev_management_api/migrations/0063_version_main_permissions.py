from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0062_version_branch_schematic_default")]
    operations = [migrations.CreateModel(
        name="VersionMainPermissionPolicy",
        fields=[
            ("main_kind", models.CharField(choices=[("structure", "结构图纸"), ("circuit", "电路图纸"), ("firmware", "固件程序"), ("schematic", "原理图")], max_length=16, primary_key=True, serialize=False)),
            ("managers", models.JSONField(default=list)),
            ("readers", models.JSONField(default=list)),
            ("writers", models.JSONField(default=list)),
            ("revision", models.PositiveBigIntegerField(default=0)),
            ("updated_at", models.DateTimeField(auto_now=True)),
        ],
        options={"db_table": "dev_version_main_permission_policies", "constraints": [models.CheckConstraint(condition=models.Q(main_kind__in=("structure", "circuit", "firmware", "schematic")), name="chk_dev_main_permission_kind")]},
    )]
