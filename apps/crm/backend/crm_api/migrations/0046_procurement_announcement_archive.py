import hashlib
import json
from zoneinfo import ZoneInfo

from django.db import migrations, models
import django.db.models.deletion


DEFAULT_SOURCE = "procurement-intelligence"
BEIJING_TIMEZONE = ZoneInfo("Asia/Shanghai")
PROVINCE_SUFFIXES = (
    "壮族自治区",
    "回族自治区",
    "维吾尔自治区",
    "特别行政区",
    "自治区",
    "省",
    "市",
)


def _hash_content(value):
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def _province_match_key(value):
    text = "".join(str(value or "").split()).casefold()
    for suffix in PROVINCE_SUFFIXES:
        if text.endswith(suffix.casefold()):
            return text[: -len(suffix)]
    return text


def _hash_payload(row):
    stored_payload = {
        "source": getattr(row, "source", "") or DEFAULT_SOURCE,
        "announcementId": row.announcement_id,
        "subscriptionName": row.subscription_name,
        "title": row.title,
        "projectCode": row.project_code,
        "projectName": row.project_name,
        "purchaserOrgName": row.purchaser_org_name,
        "bidSupplierOrgName": row.bid_supplier_org_name,
        "purchaseWayName": row.purchase_way_name,
        "firstAnnTypeName": row.first_ann_type_name,
        "secondAnnTypeName": row.second_ann_type_name,
        "provinceName": row.province_name,
        "cityName": row.city_name,
        "announcementUrl": row.announcement_url,
        "releasedTime": row.released_time.isoformat() if row.released_time else "",
        "applyExpireTime": row.apply_expire_time.isoformat() if row.apply_expire_time else "",
        "tenderExpireTime": row.tender_expire_time.isoformat() if row.tender_expire_time else "",
        "budgetAmount": str(row.budget_amount) if row.budget_amount is not None else "",
        "bidAmount": str(row.bid_amount) if row.bid_amount is not None else "",
        "content": row.content,
    }
    rule_input = {
        "title": str(row.title or "").strip().casefold(),
        "content": str(row.content or "").casefold(),
        "purchaser": str(row.purchaser_org_name or "").strip().casefold(),
        "province": _province_match_key(row.province_name),
    }
    encoded = json.dumps(rule_input, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    stored_payload.pop("content", None)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), stored_payload


def _beijing_date(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.date()
    return value.astimezone(BEIJING_TIMEZONE).date()


def backfill_archive(apps, schema_editor):
    Announcement = apps.get_model("crm_api", "CrmProcurementAnnouncement")
    Archive = apps.get_model("crm_api", "CrmProcurementAnnouncementArchive")
    Evaluation = apps.get_model("crm_api", "CrmProcurementAnnouncementRuleEvaluation")
    Processed = apps.get_model("crm_api", "CrmProcurementProcessedAnnouncement")
    Recipient = apps.get_model("crm_api", "CrmProcurementAnnouncementRecipient")
    rows = []
    pool_updates = []
    for row in Announcement.objects.all().iterator(chunk_size=500):
        content = str(row.content or "")
        if not content.strip():
            continue
        payload_hash, payload = _hash_payload(row)
        content_hash = _hash_content(content)
        source = str(getattr(row, "source", "") or DEFAULT_SOURCE).strip() or DEFAULT_SOURCE
        rows.append(Archive(
            source=source,
            announcement_id=row.announcement_id,
            subscription_name=row.subscription_name,
            title=row.title,
            project_code=row.project_code,
            project_name=row.project_name,
            purchaser_org_name=row.purchaser_org_name,
            bid_supplier_org_name=row.bid_supplier_org_name,
            purchase_way_name=row.purchase_way_name,
            first_ann_type_name=row.first_ann_type_name,
            second_ann_type_name=row.second_ann_type_name,
            province_name=row.province_name,
            city_name=row.city_name,
            announcement_url=row.announcement_url,
            released_time=row.released_time,
            apply_expire_time=row.apply_expire_time,
            tender_expire_time=row.tender_expire_time,
            budget_amount=row.budget_amount,
            bid_amount=row.bid_amount,
            content=content,
            content_is_full=False,
            source_payload=payload,
            content_hash=content_hash,
            payload_hash=payload_hash,
            last_source_date=_beijing_date(row.released_time),
        ))
        row.source = source
        row.content_hash = content_hash
        row.last_seen_at = row.imported_at or row.created_at
        pool_updates.append(row)
        if len(rows) >= 500:
            Archive.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)
            Announcement.objects.bulk_update(
                pool_updates,
                ["source", "content_hash", "last_seen_at"],
                batch_size=500,
            )
            rows = []
            pool_updates = []
    if rows:
        Archive.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)
        Announcement.objects.bulk_update(
            pool_updates,
            ["source", "content_hash", "last_seen_at"],
            batch_size=500,
        )

    archives_by_announcement_id = {
        str(row.announcement_id): row
        for row in Archive.objects.filter(source=DEFAULT_SOURCE).only(
            "id",
            "announcement_id",
            "content_hash",
            "payload_hash",
        )
    }
    evaluation_rows = []
    recipient_updates = []
    for recipient in Recipient.objects.all().iterator(chunk_size=500):
        archive = archives_by_announcement_id.get(str(recipient.announcement_id))
        if archive is None:
            continue
        recipient.content_hash = archive.content_hash
        recipient_updates.append(recipient)
        evaluation_rows.append(Evaluation(
            archive_id=archive.id,
            user_id=recipient.user_id,
            decision="keep",
            rule_mode=recipient.rule_mode,
            rule_revision=recipient.rule_revision,
            matched_fields=recipient.matched_fields,
            content_hash=archive.content_hash,
            match_hash=archive.payload_hash,
        ))
        if len(evaluation_rows) >= 500:
            Evaluation.objects.bulk_create(evaluation_rows, batch_size=500, ignore_conflicts=True)
            Recipient.objects.bulk_update(recipient_updates, ["content_hash"], batch_size=500)
            evaluation_rows = []
            recipient_updates = []
    if evaluation_rows:
        Evaluation.objects.bulk_create(evaluation_rows, batch_size=500, ignore_conflicts=True)
        Recipient.objects.bulk_update(recipient_updates, ["content_hash"], batch_size=500)

    processed_updates = []
    for processed in Processed.objects.filter(source=DEFAULT_SOURCE).iterator(chunk_size=500):
        archive = archives_by_announcement_id.get(str(processed.announcement_id))
        if archive is None:
            continue
        processed.content_hash = archive.content_hash
        processed.payload_hash = archive.payload_hash
        processed.last_seen_at = processed.processed_at
        processed.last_evaluated_at = processed.processed_at
        processed_updates.append(processed)
        if len(processed_updates) >= 500:
            Processed.objects.bulk_update(
                processed_updates,
                ["content_hash", "payload_hash", "last_seen_at", "last_evaluated_at"],
                batch_size=500,
            )
            processed_updates = []
    if processed_updates:
        Processed.objects.bulk_update(
            processed_updates,
            ["content_hash", "payload_hash", "last_seen_at", "last_evaluated_at"],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0045_crmopportunityproduct_salesperson_price"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmprocurementannouncementrecipient",
            name="content_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmprocurementprocessedannouncement",
            name="content_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmprocurementprocessedannouncement",
            name="payload_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmprocurementprocessedannouncement",
            name="last_seen_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="crmprocurementprocessedannouncement",
            name="last_evaluated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="crmprocurementprocessedannouncement",
            name="source",
            field=models.CharField(default="procurement-intelligence", max_length=64),
        ),
        migrations.AddField(
            model_name="crmprocurementannouncement",
            name="source",
            field=models.CharField(
                blank=True,
                default="procurement-intelligence",
                max_length=64,
            ),
        ),
        migrations.AddField(
            model_name="crmprocurementannouncement",
            name="content_hash",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmprocurementannouncement",
            name="last_seen_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="crmprocurementannouncement",
            index=models.Index(
                fields=["source", "announcement_id"],
                name="idx_crm_proc_source_id",
            ),
        ),
        migrations.CreateModel(
            name="CrmProcurementAnnouncementArchive",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("source", models.CharField(default="procurement-intelligence", max_length=64)),
                ("announcement_id", models.CharField(max_length=128)),
                ("subscription_name", models.CharField(blank=True, default="", max_length=128)),
                ("title", models.TextField(blank=True, default="")),
                ("project_code", models.CharField(blank=True, default="", max_length=128)),
                ("project_name", models.TextField(blank=True, default="")),
                ("purchaser_org_name", models.TextField(blank=True, default="")),
                ("bid_supplier_org_name", models.TextField(blank=True, default="")),
                ("purchase_way_name", models.CharField(blank=True, default="", max_length=128)),
                ("first_ann_type_name", models.CharField(blank=True, default="", max_length=64)),
                ("second_ann_type_name", models.CharField(blank=True, default="", max_length=64)),
                ("province_name", models.CharField(blank=True, default="", max_length=128)),
                ("city_name", models.CharField(blank=True, default="", max_length=128)),
                ("announcement_url", models.TextField(blank=True, default="")),
                ("released_time", models.DateTimeField(blank=True, null=True)),
                ("apply_expire_time", models.DateTimeField(blank=True, null=True)),
                ("tender_expire_time", models.DateTimeField(blank=True, null=True)),
                ("budget_amount", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True)),
                ("bid_amount", models.DecimalField(blank=True, decimal_places=2, max_digits=16, null=True)),
                ("content", models.TextField(blank=True, default="")),
                ("content_is_full", models.BooleanField(default=False)),
                ("source_payload", models.JSONField(blank=True, default=dict)),
                ("content_hash", models.CharField(blank=True, default="", max_length=64)),
                ("payload_hash", models.CharField(blank=True, default="", max_length=64)),
                ("last_source_date", models.DateField(blank=True, null=True)),
                ("first_seen_at", models.DateTimeField(auto_now_add=True)),
                ("last_seen_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "crm_procurement_announcement_archive",
                "ordering": ["-released_time", "source", "announcement_id"],
                "indexes": [
                    models.Index(fields=["source", "last_seen_at"], name="idx_crm_proc_arc_source_seen"),
                    models.Index(fields=["content_hash"], name="idx_crm_proc_arc_content_hash"),
                    models.Index(fields=["last_source_date"], name="idx_crm_proc_arc_source_date"),
                    models.Index(fields=["province_name", "released_time"], name="idx_crm_proc_arc_prov_rel"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("source", "announcement_id"),
                        name="uniq_crm_proc_archive_source_id",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="CrmProcurementAnnouncementRuleEvaluation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("user_id", models.CharField(max_length=64)),
                ("decision", models.CharField(max_length=32)),
                ("rule_mode", models.CharField(default="custom", max_length=16)),
                ("rule_revision", models.PositiveBigIntegerField(default=1)),
                ("matched_fields", models.JSONField(blank=True, default=list)),
                ("content_hash", models.CharField(blank=True, default="", max_length=64)),
                ("match_hash", models.CharField(blank=True, default="", max_length=64)),
                ("evaluated_at", models.DateTimeField(auto_now=True)),
                ("first_evaluated_at", models.DateTimeField(auto_now_add=True)),
                (
                    "archive",
                    models.ForeignKey(
                        db_column="archive_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="rule_evaluations",
                        to="crm_api.crmprocurementannouncementarchive",
                    ),
                ),
            ],
            options={
                "db_table": "crm_procurement_announcement_rule_evaluations",
                "ordering": ["archive_id", "user_id"],
                "indexes": [
                    models.Index(fields=["user_id", "decision"], name="idx_crm_proc_eval_user_dec"),
                    models.Index(fields=["archive", "content_hash"], name="idx_crm_proc_eval_arc_hash"),
                    models.Index(fields=["archive", "match_hash"], name="idx_crm_proc_eval_match"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("archive", "user_id", "content_hash", "match_hash", "rule_revision"),
                        name="uniq_crm_proc_eval_version",
                    ),
                ],
            },
        ),
        migrations.RunPython(backfill_archive, migrations.RunPython.noop),
    ]
