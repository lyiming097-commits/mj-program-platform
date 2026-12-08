import uuid

import django.db.models.deletion
from django.db import migrations, models


def ensure_contract_product_line_ids(apps, schema_editor):
    contract_model = apps.get_model("crm_api", "CrmContract")
    for contract in contract_model.objects.all().iterator(chunk_size=200):
        details = contract.details if isinstance(contract.details, dict) else {}
        product_lines = details.get("productLines") if isinstance(details.get("productLines"), list) else []
        changed = False
        seen = set()
        for line in product_lines:
            if not isinstance(line, dict):
                continue
            line_id = str(line.get("id") or "").strip()
            if not line_id or line_id in seen:
                line_id = f"contract-line-{uuid.uuid4().hex[:16]}"
                line["id"] = line_id
                changed = True
            seen.add(line_id)
        if changed:
            details["productLines"] = product_lines
            contract.details = details
            contract.save(update_fields=["details"])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0037_crm_expense_records"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmShipmentRecord",
            fields=[
                ("shipment_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("contract_no", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("project_name", models.CharField(blank=True, default="", max_length=255)),
                ("customer_name", models.CharField(blank=True, default="", max_length=255)),
                ("shipment_date", models.CharField(db_index=True, max_length=32)),
                ("shipment_no", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("logistics_company", models.CharField(blank=True, default="", max_length=128)),
                ("tracking_no", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("consignee", models.CharField(blank=True, default="", max_length=128)),
                ("consignee_phone", models.CharField(blank=True, default="", max_length=64)),
                ("delivery_address", models.TextField(blank=True, default="")),
                ("note", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[("有效", "有效"), ("已作废", "已作废")],
                        db_index=True,
                        default="有效",
                        max_length=16,
                    ),
                ),
                ("created_by", models.CharField(blank=True, db_index=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "contract",
                    models.ForeignKey(
                        db_column="contract_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="shipment_records",
                        to="crm_api.crmcontract",
                    ),
                ),
            ],
            options={
                "db_table": "crm_shipment_records",
                "ordering": ["-shipment_date", "-created_at", "shipment_id"],
                "indexes": [
                    models.Index(fields=["contract", "status"], name="idx_crm_ship_contract_status"),
                    models.Index(fields=["shipment_date", "status"], name="idx_crm_ship_date_status"),
                    models.Index(fields=["created_by", "status"], name="idx_crm_ship_creator_status"),
                ],
            },
        ),
        migrations.CreateModel(
            name="CrmShipmentItem",
            fields=[
                ("item_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("product_line_id", models.CharField(max_length=128)),
                ("product_archive_id", models.BigIntegerField(blank=True, null=True)),
                ("kingdee_code", models.CharField(blank=True, default="", max_length=128)),
                ("product_name", models.CharField(blank=True, default="", max_length=255)),
                ("spec_model", models.CharField(blank=True, default="", max_length=255)),
                ("brand_model", models.CharField(blank=True, default="", max_length=255)),
                ("unit", models.CharField(blank=True, default="", max_length=32)),
                ("contract_quantity_snapshot", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("shipped_quantity", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "shipment",
                    models.ForeignKey(
                        db_column="shipment_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="items",
                        to="crm_api.crmshipmentrecord",
                    ),
                ),
            ],
            options={
                "db_table": "crm_shipment_items",
                "ordering": ["sort_order", "item_id"],
                "indexes": [
                    models.Index(fields=["shipment", "sort_order"], name="idx_crm_ship_item_order"),
                    models.Index(fields=["product_line_id"], name="idx_crm_ship_item_line"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("shipment", "product_line_id"),
                        name="uniq_crm_ship_line",
                    ),
                ],
            },
        ),
        migrations.RunPython(ensure_contract_product_line_ids, migrations.RunPython.noop),
    ]
