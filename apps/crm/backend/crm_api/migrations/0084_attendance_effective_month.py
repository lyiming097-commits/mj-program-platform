from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0083_builtin_no_attendance_group")]
    operations = [
        migrations.AddField(model_name="crmattendancegroupmonthsetting", name="rule_source", field=models.CharField(default="legacy", max_length=16)),
        migrations.AddField(model_name="crmattendancegroupmonthsetting", name="group_name", field=models.CharField(blank=True, default="", max_length=64)),
        migrations.CreateModel(
            name="CrmAttendanceConfigurationVersion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(max_length=16)),
                ("subject_key", models.CharField(max_length=128)),
                ("effective_month", models.DateField()),
                ("configuration", models.JSONField(default=dict)),
                ("changed_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_attendance_configuration_versions",
                "indexes": [models.Index(fields=["kind", "subject_key", "effective_month"], name="idx_crm_attn_config_month")],
                "constraints": [models.UniqueConstraint(fields=("kind", "subject_key", "effective_month"), name="uniq_crm_attn_config_month")],
            },
        ),
    ]
