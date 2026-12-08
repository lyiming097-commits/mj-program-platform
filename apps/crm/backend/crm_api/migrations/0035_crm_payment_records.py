import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0034_crm_contract_sources"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmPaymentRecord",
            fields=[
                ("record_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("customer_name", models.CharField(blank=True, default="", max_length=255)),
                ("customer_business_info", models.JSONField(blank=True, default=dict)),
                ("company_name", models.CharField(blank=True, default="", max_length=255)),
                ("company_business_info", models.JSONField(blank=True, default=dict)),
                ("contract_items", models.JSONField(blank=True, default=list)),
                ("non_contract_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("total_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("payment_method", models.CharField(blank=True, default="", max_length=64)),
                ("note", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[("收款登记", "收款登记"), ("已收款", "已收款"), ("已作废", "已作废")],
                        db_index=True,
                        default="收款登记",
                        max_length=16,
                    ),
                ),
                ("payment_number", models.CharField(blank=True, db_index=True, default="", max_length=128)),
                ("payment_date", models.CharField(blank=True, default="", max_length=32)),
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
                        related_name="payment_records",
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
                        related_name="payment_records",
                        to="crm_api.crmcustomer",
                    ),
                ),
            ],
            options={
                "db_table": "crm_payment_records",
                "ordering": ["-updated_at", "record_id"],
                "indexes": [
                    models.Index(fields=["customer", "status"], name="idx_crm_pay_cust_status"),
                    models.Index(fields=["payment_number", "status"], name="idx_crm_pay_no_status"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(payment_number__gt="") & ~models.Q(status="已作废"),
                        fields=("payment_number",),
                        name="uniq_crm_payment_number_active",
                    ),
                ],
            },
        ),
    ]
