import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0032_procurement_personal_rules"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmInvoiceApplication",
            fields=[
                ("application_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("customer_name", models.CharField(blank=True, default="", max_length=255)),
                ("customer_business_info", models.JSONField(blank=True, default=dict)),
                ("company_name", models.CharField(blank=True, default="", max_length=255)),
                ("company_business_info", models.JSONField(blank=True, default=dict)),
                ("contract_items", models.JSONField(blank=True, default=list)),
                ("non_contract_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("total_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("invoice_type", models.CharField(blank=True, default="", max_length=64)),
                ("note", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[("申请开票", "申请开票"), ("已开票", "已开票"), ("已作废", "已作废")],
                        db_index=True,
                        default="申请开票",
                        max_length=16,
                    ),
                ),
                ("invoice_number", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("invoice_date", models.CharField(blank=True, default="", max_length=32)),
                ("attachment", models.JSONField(blank=True, default=dict)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "company_entity",
                    models.ForeignKey(
                        blank=True,
                        db_column="company_entity_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="invoice_applications",
                        to="crm_api.crmcompanyentity",
                    ),
                ),
                (
                    "customer",
                    models.ForeignKey(
                        blank=True,
                        db_column="customer_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="invoice_applications",
                        to="crm_api.crmcustomer",
                    ),
                ),
            ],
            options={
                "db_table": "crm_invoice_applications",
                "ordering": ["-updated_at", "application_id"],
                "indexes": [
                    models.Index(fields=["customer", "status"], name="idx_crm_inv_cust_status"),
                    models.Index(fields=["invoice_number", "status"], name="idx_crm_inv_no_status"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(invoice_number__gt="") & ~models.Q(status="已作废"),
                        fields=("invoice_number",),
                        name="uniq_crm_invoice_number_active",
                    ),
                ],
            },
        ),
    ]
