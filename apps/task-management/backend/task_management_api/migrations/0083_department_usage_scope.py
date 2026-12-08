from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0082_department_collaboration")]

    operations = [
        migrations.CreateModel(name="TaskDepartmentUsageScope", fields=[
            ("key", models.CharField(default="default", max_length=32, primary_key=True, serialize=False)),
            ("rules", models.JSONField(default=list)),
            ("revision", models.PositiveBigIntegerField(default=1)),
            ("updated_by", models.CharField(blank=True, default="", max_length=64)),
            ("updated_at", models.DateTimeField(auto_now=True)),
        ], options={"db_table": "task_department_usage_scope"}),
        migrations.CreateModel(name="TaskDepartmentUsageAudit", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("before_rules", models.JSONField(null=True)),
            ("after_rules", models.JSONField(default=list)),
            ("revision", models.PositiveBigIntegerField()),
            ("org_revision", models.PositiveBigIntegerField()),
            ("user_id", models.CharField(max_length=64)),
            ("actor_user_id", models.CharField(max_length=64)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ], options={"db_table": "task_department_usage_audits"}),
    ]
