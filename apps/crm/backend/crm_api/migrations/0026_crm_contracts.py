import uuid
from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion


def copy_legacy_contracts(apps, schema_editor):
    opportunity_model = apps.get_model("crm_api", "CrmOpportunity")
    contract_model = apps.get_model("crm_api", "CrmContract")
    pending_stages = {"项目待审", "合同待审"}
    signed_stages = {"项目签订", "合同签订"}
    rows = []
    for opportunity in opportunity_model.objects.filter(
        deleted_at__isnull=True,
        stage__in=pending_stages | signed_stages,
    ).iterator(chunk_size=500):
        details = opportunity.contract_details if isinstance(opportunity.contract_details, dict) else {}
        contract_no = str(details.get("contractNo") or "").strip()
        legacy_id = f"legacy-{uuid.uuid5(uuid.NAMESPACE_URL, str(opportunity.opportunity_id)).hex}"
        rows.append(contract_model(
            contract_id=legacy_id,
            opportunity_id=opportunity.opportunity_id,
            contract_no=contract_no,
            contract_type=str(opportunity.contract_type or "").strip(),
            signing_company=str(opportunity.signing_company or "").strip(),
            signing_date=str(opportunity.contract_signing_date or "").strip(),
            buyer_name=str(details.get("buyerName") or opportunity.customer_name or "").strip(),
            seller_name=str(details.get("sellerName") or "").strip(),
            contract_amount=opportunity.our_amount or Decimal("0"),
            project_total_amount=opportunity.total_amount or Decimal("0"),
            status="待审核" if opportunity.stage in pending_stages else "已签订",
            details=details,
            auxiliary_expenses=opportunity.auxiliary_expenses if isinstance(opportunity.auxiliary_expenses, list) else [],
            created_by=str(opportunity.created_by or "").strip(),
            created_at=opportunity.created_at,
            updated_at=opportunity.updated_at,
        ))
        if len(rows) >= 500:
            contract_model.objects.bulk_create(rows, ignore_conflicts=True)
            rows = []
    if rows:
        contract_model.objects.bulk_create(rows, ignore_conflicts=True)


def remove_legacy_contracts(apps, schema_editor):
    contract_model = apps.get_model("crm_api", "CrmContract")
    contract_model.objects.filter(contract_id__startswith="legacy-").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0025_alter_crmopportunity_order_type"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmContract",
            fields=[
                ("contract_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("contract_no", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("contract_type", models.CharField(blank=True, default="", max_length=32)),
                ("signing_company", models.CharField(blank=True, default="", max_length=128)),
                ("signing_date", models.CharField(blank=True, default="", max_length=32)),
                ("buyer_name", models.CharField(blank=True, default="", max_length=255)),
                ("seller_name", models.CharField(blank=True, default="", max_length=255)),
                ("contract_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("project_total_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("status", models.CharField(blank=True, db_index=True, default="待审核", max_length=32)),
                ("details", models.JSONField(blank=True, default=dict)),
                ("auxiliary_expenses", models.JSONField(blank=True, default=list)),
                ("deleted_at", models.DateTimeField(blank=True, db_index=True, null=True)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("opportunity", models.ForeignKey(db_column="opportunity_id", on_delete=django.db.models.deletion.CASCADE, related_name="contracts", to="crm_api.crmopportunity")),
            ],
            options={
                "db_table": "crm_contracts",
                "ordering": ["-updated_at", "contract_id"],
            },
        ),
        migrations.AddIndex(
            model_name="crmcontract",
            index=models.Index(fields=["opportunity", "deleted_at"], name="idx_crm_contract_opp_del"),
        ),
        migrations.AddIndex(
            model_name="crmcontract",
            index=models.Index(fields=["status", "deleted_at"], name="idx_crm_contract_status_del"),
        ),
        migrations.RunPython(copy_legacy_contracts, remove_legacy_contracts),
    ]
