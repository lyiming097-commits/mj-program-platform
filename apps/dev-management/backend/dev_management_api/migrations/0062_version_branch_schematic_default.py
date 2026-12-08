from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0061_version_verification"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="versionbranch",
            name="chk_dev_default_main_kind",
        ),
        migrations.AlterField(
            model_name="versionbranch",
            name="default_main_kind",
            field=models.CharField(
                blank=True,
                choices=[
                    ("structure", "结构图纸"),
                    ("circuit", "电路图纸"),
                    ("firmware", "固件程序"),
                    ("schematic", "原理图"),
                ],
                editable=False,
                max_length=16,
                null=True,
            ),
        ),
        migrations.AddConstraint(
            model_name="versionbranch",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(default_main_kind__isnull=True)
                    | models.Q(
                        default_main_kind__in=("structure", "circuit", "firmware", "schematic"),
                        product_source="archive",
                        branch_type="main",
                    )
                ),
                name="chk_dev_default_main_kind",
            ),
        ),
    ]
