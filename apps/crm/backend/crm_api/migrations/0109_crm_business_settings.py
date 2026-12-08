from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0108_workbench_direct_contracts")]

    operations = [
        migrations.CreateModel(
            name="CrmBusinessSettingVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=64)),
                ("revision", models.PositiveBigIntegerField()),
                ("settings", models.JSONField(default=dict)),
                ("reason", models.CharField(blank=True, default="", max_length=500)),
                ("updated_by", models.CharField(max_length=64)),
                ("updated_by_name", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "crm_business_setting_versions",
                "ordering": ["-revision"],
                "constraints": [models.UniqueConstraint(fields=("key", "revision"), name="uniq_crm_business_setting_revision")],
            },
        ),
    ]
