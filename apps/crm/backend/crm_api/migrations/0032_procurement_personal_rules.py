import django.db.models.deletion
from django.db import migrations, models


def backfill_procurement_recipients(apps, schema_editor):
    Announcement = apps.get_model("crm_api", "CrmProcurementAnnouncement")
    Opportunity = apps.get_model("crm_api", "CrmOpportunity")
    Recipient = apps.get_model("crm_api", "CrmProcurementAnnouncementRecipient")

    converted_by_announcement = {}
    for announcement_id, opportunity_id, owner_user_id in (
        Opportunity.objects
        .filter(deleted_at__isnull=True, lead_source="乐采")
        .exclude(lecai_announcement_id="")
        .exclude(owner_user_id="")
        .values_list("lecai_announcement_id", "opportunity_id", "owner_user_id")
    ):
        converted_by_announcement.setdefault(str(announcement_id), {})[str(owner_user_id)] = str(opportunity_id)

    rows = []
    for announcement in Announcement.objects.all().iterator(chunk_size=500):
        related_ids = [str(value or "").strip() for value in (announcement.related_user_ids or [])]
        related_names = [str(value or "").strip() for value in (announcement.related_user_names or [])]
        pending_ids = {str(value or "").strip() for value in (announcement.pending_user_ids or [])}
        ignored_by_user = {
            str(item.get("userId") or "").strip(): item
            for item in (announcement.ignore_reasons or [])
            if isinstance(item, dict) and str(item.get("userId") or "").strip()
        }
        converted_users = converted_by_announcement.get(str(announcement.announcement_id), {})
        for index, user_id in enumerate(related_ids):
            if not user_id:
                continue
            ignored = ignored_by_user.get(user_id, {})
            if user_id in pending_ids:
                status = "pending"
            elif user_id in converted_users:
                status = "converted"
            else:
                status = "ignored"
            rows.append(Recipient(
                announcement_id=announcement.announcement_id,
                user_id=user_id,
                user_name=(related_names[index] if index < len(related_names) else ""),
                status=status,
                rule_mode="legacy",
                rule_revision=1,
                ignore_reason=str(ignored.get("reason") or ""),
                ignored_at=None,
                converted_opportunity_id=converted_users.get(user_id, ""),
            ))
        if len(rows) >= 1000:
            Recipient.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)
            rows = []
    if rows:
        Recipient.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0031_crmcontract_contract_stage"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmProcurementUserRule",
            fields=[
                ("mode", models.CharField(default="custom", max_length=16)),
                ("keywords", models.JSONField(blank=True, default=dict)),
                ("enabled", models.JSONField(blank=True, default=dict)),
                ("revision", models.PositiveBigIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="crm_api.employee")),
                ("user", models.OneToOneField(db_column="user_id", on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name="+", serialize=False, to="crm_api.employee")),
            ],
            options={
                "db_table": "crm_procurement_user_rules",
                "ordering": ["user_id"],
            },
        ),
        migrations.CreateModel(
            name="CrmProcurementAnnouncementRecipient",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.CharField(max_length=64)),
                ("user_name", models.CharField(blank=True, default="", max_length=255)),
                ("status", models.CharField(choices=[("pending", "待处理"), ("ignored", "已忽略"), ("converted", "已转化")], default="pending", max_length=16)),
                ("rule_mode", models.CharField(default="template", max_length=16)),
                ("rule_revision", models.PositiveBigIntegerField(default=1)),
                ("matched_fields", models.JSONField(blank=True, default=list)),
                ("ignore_reason", models.TextField(blank=True, default="")),
                ("ignored_at", models.DateTimeField(blank=True, null=True)),
                ("converted_opportunity_id", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("announcement", models.ForeignKey(db_column="announcement_id", on_delete=django.db.models.deletion.CASCADE, related_name="recipients", to="crm_api.crmprocurementannouncement")),
            ],
            options={
                "db_table": "crm_procurement_announcement_recipients",
                "ordering": ["announcement_id", "user_name", "user_id"],
                "indexes": [
                    models.Index(fields=["user_id", "status"], name="idx_crm_proc_rec_user_status"),
                    models.Index(fields=["status", "updated_at"], name="idx_crm_proc_rec_status_time"),
                ],
                "constraints": [
                    models.UniqueConstraint(fields=("announcement", "user_id"), name="uniq_crm_proc_recipient_user"),
                ],
            },
        ),
        migrations.RunPython(backfill_procurement_recipients, migrations.RunPython.noop),
    ]
