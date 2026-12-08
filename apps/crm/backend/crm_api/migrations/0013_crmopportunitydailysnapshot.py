from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0012_remove_crmopportunity_party_info"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmOpportunityDailySnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("snapshot_date", models.DateField(db_index=True)),
                ("captured_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("opportunity_id", models.CharField(max_length=64)),
                ("opportunity_name", models.CharField(blank=True, default="", max_length=255)),
                ("customer_id", models.CharField(blank=True, default="", max_length=64)),
                ("customer_name", models.CharField(blank=True, default="", max_length=255)),
                ("stage", models.CharField(blank=True, default="", max_length=64)),
                ("status", models.CharField(blank=True, default="", max_length=32)),
                ("is_deleted", models.BooleanField(default=False)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                ("owner_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("owner_name", models.CharField(blank=True, default="", max_length=128)),
                ("department_id", models.CharField(blank=True, default="", max_length=64)),
                ("department_name", models.CharField(blank=True, default="", max_length=255)),
                ("business_user_id", models.CharField(blank=True, default="", max_length=64)),
                ("business_user_name", models.CharField(blank=True, default="", max_length=255)),
                ("order_type", models.CharField(blank=True, default="", max_length=64)),
                ("project_situation", models.CharField(blank=True, default="", max_length=32)),
                ("integration_work_types", models.JSONField(blank=True, default=list)),
                ("lead_source", models.CharField(blank=True, default="", max_length=32)),
                ("project_time", models.CharField(blank=True, default="", max_length=16)),
                ("expected_close_date", models.CharField(blank=True, default="", max_length=32)),
                ("our_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("total_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_opportunity_daily_snapshots",
                "ordering": ["-snapshot_date", "stage", "opportunity_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="crmopportunitydailysnapshot",
            constraint=models.UniqueConstraint(fields=("snapshot_date", "opportunity_id"), name="uniq_crm_opp_snapshot_day"),
        ),
        migrations.AddIndex(
            model_name="crmopportunitydailysnapshot",
            index=models.Index(fields=["snapshot_date", "stage", "status"], name="idx_crm_opp_snap_stage"),
        ),
        migrations.AddIndex(
            model_name="crmopportunitydailysnapshot",
            index=models.Index(fields=["snapshot_date", "owner_user_id"], name="idx_crm_opp_snap_owner"),
        ),
        migrations.AddIndex(
            model_name="crmopportunitydailysnapshot",
            index=models.Index(fields=["snapshot_date", "department_id"], name="idx_crm_opp_snap_dept"),
        ),
        migrations.AddIndex(
            model_name="crmopportunitydailysnapshot",
            index=models.Index(fields=["snapshot_date", "business_user_id"], name="idx_crm_opp_snap_biz"),
        ),
        migrations.AddIndex(
            model_name="crmopportunitydailysnapshot",
            index=models.Index(fields=["snapshot_date", "order_type"], name="idx_crm_opp_snap_order"),
        ),
    ]
