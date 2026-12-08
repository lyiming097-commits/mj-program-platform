import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0036_payment_records_direct_receipt"),
    ]

    operations = [
        migrations.CreateModel(
            name="CrmExpenseRecord",
            fields=[
                ("expense_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("expense_type", models.CharField(blank=True, default="其他", max_length=64)),
                ("expense_date", models.CharField(blank=True, default="", max_length=32)),
                ("company_name", models.CharField(blank=True, default="", max_length=255)),
                ("total_amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("note", models.TextField(blank=True, default="")),
                ("attachments", models.JSONField(blank=True, default=list)),
                (
                    "status",
                    models.CharField(
                        choices=[("待分摊", "待分摊"), ("分摊中", "分摊中"), ("已归集", "已归集")],
                        db_index=True,
                        default="待分摊",
                        max_length=16,
                    ),
                ),
                ("created_by", models.CharField(blank=True, db_index=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("deleted_at", models.DateTimeField(blank=True, db_index=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "company_entity",
                    models.ForeignKey(
                        blank=True,
                        db_column="company_entity_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="expense_records",
                        to="crm_api.crmcompanyentity",
                    ),
                ),
            ],
            options={
                "db_table": "crm_expense_records",
                "ordering": ["-expense_date", "-updated_at", "expense_id"],
                "indexes": [
                    models.Index(fields=["status", "deleted_at"], name="idx_crm_exp_status_del"),
                    models.Index(fields=["expense_date", "deleted_at"], name="idx_crm_exp_date_del"),
                    models.Index(fields=["created_by", "deleted_at"], name="idx_crm_exp_creator_del"),
                ],
            },
        ),
        migrations.CreateModel(
            name="CrmExpenseAllocation",
            fields=[
                ("allocation_id", models.CharField(max_length=64, primary_key=True, serialize=False)),
                (
                    "target_level",
                    models.CharField(
                        choices=[("salesperson", "业务员"), ("customer", "客户"), ("contract", "合同")],
                        max_length=16,
                    ),
                ),
                ("salesperson_user_id", models.CharField(blank=True, db_index=True, default="", max_length=64)),
                ("salesperson_name", models.CharField(blank=True, default="", max_length=255)),
                ("customer_name", models.CharField(blank=True, default="", max_length=255)),
                ("contract_no", models.CharField(blank=True, default="", max_length=128)),
                ("project_name", models.CharField(blank=True, default="", max_length=255)),
                ("amount", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "contract",
                    models.ForeignKey(
                        blank=True,
                        db_column="contract_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="expense_allocations",
                        to="crm_api.crmcontract",
                    ),
                ),
                (
                    "customer",
                    models.ForeignKey(
                        blank=True,
                        db_column="customer_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="expense_allocations",
                        to="crm_api.crmcustomer",
                    ),
                ),
                (
                    "expense",
                    models.ForeignKey(
                        db_column="expense_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="allocations",
                        to="crm_api.crmexpenserecord",
                    ),
                ),
            ],
            options={
                "db_table": "crm_expense_allocations",
                "ordering": ["sort_order", "allocation_id"],
                "indexes": [
                    models.Index(fields=["expense", "sort_order"], name="idx_crm_exp_alloc_order"),
                    models.Index(fields=["customer"], name="idx_crm_exp_alloc_cust"),
                    models.Index(fields=["contract"], name="idx_crm_exp_alloc_contract"),
                ],
            },
        ),
    ]
