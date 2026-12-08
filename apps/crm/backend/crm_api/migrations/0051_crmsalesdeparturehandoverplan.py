from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0050_crm_work_logs"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmSalesDepartureHandoverPlan",
            fields=[
                ("employee_user_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("employee_name", models.CharField(blank=True, default="", max_length=255)),
                ("leader_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("leader_name", models.CharField(blank=True, default="", max_length=255)),
                ("department_ids", models.JSONField(blank=True, default=list)),
                ("department_names", models.JSONField(blank=True, default=list)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("ready", "已预设"),
                            ("pending", "待交接"),
                            ("completed", "已交接"),
                            ("attention", "需处理"),
                        ],
                        db_index=True,
                        default="ready",
                        max_length=16,
                    ),
                ),
                ("reason", models.TextField(blank=True, default="")),
                ("opportunity_count", models.PositiveIntegerField(default=0)),
                ("active_opportunity_count", models.PositiveIntegerField(default=0)),
                ("deleted_opportunity_count", models.PositiveIntegerField(default=0)),
                ("departure_detected_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_sales_departure_handover_plans",
                "ordering": ["state", "employee_name", "employee_user_id"],
                "indexes": [
                    models.Index(fields=["state", "updated_at"], name="idx_crm_depart_plan_state"),
                ],
            },
        ),
    ]
