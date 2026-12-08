import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0018_crmopportunity_contract_details"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmProcurementProcessedAnnouncement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source", models.CharField(default="procurement-intelligence", max_length=32)),
                ("announcement_id", models.CharField(max_length=128)),
                ("released_date", models.DateField(blank=True, null=True)),
                ("decision", models.CharField(max_length=32)),
                ("rule_revision", models.PositiveBigIntegerField(default=1)),
                ("processed_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "crm_procurement_processed_announcements",
                "ordering": ["-processed_at", "source", "announcement_id"],
                "indexes": [
                    models.Index(fields=["released_date", "processed_at"], name="idx_crm_proc_done_date"),
                    models.Index(fields=["decision", "processed_at"], name="idx_crm_proc_done_decision"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("source", "announcement_id"),
                        name="uniq_crm_proc_processed_source_id",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="CrmProcurementRuleSetting",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("setting_key", models.CharField(default="default", max_length=64, unique=True)),
                ("keywords", models.JSONField(blank=True, default=dict)),
                ("enabled", models.JSONField(blank=True, default=dict)),
                ("api_key_ciphertext", models.TextField(blank=True, default="")),
                ("api_key_tail", models.CharField(blank=True, default="", max_length=8)),
                ("revision", models.PositiveBigIntegerField(default=1)),
                ("sync_status", models.CharField(blank=True, default="never", max_length=32)),
                ("last_sync_started_at", models.DateTimeField(blank=True, null=True)),
                ("last_sync_finished_at", models.DateTimeField(blank=True, null=True)),
                ("last_sync_success_at", models.DateTimeField(blank=True, null=True)),
                ("last_sync_stats", models.JSONField(blank=True, default=dict)),
                ("last_sync_error", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="crm_api.employee",
                    ),
                ),
            ],
            options={
                "db_table": "crm_procurement_rule_settings",
                "ordering": ["setting_key"],
            },
        ),
    ]
