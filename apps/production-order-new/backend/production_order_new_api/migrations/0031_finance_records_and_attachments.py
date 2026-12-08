import uuid

import django.db.models.deletion
from django.db import migrations, models


def populate_expense_allocation_targets(apps, schema_editor):
    allocation_model = apps.get_model("production_order_new_api", "ExpenseAllocation")
    for allocation in allocation_model.objects.filter(target_id="").iterator():
        allocation.target_level = "order"
        allocation.target_id = str(allocation.order_id or "")
        allocation.target_snapshot = {"orderNo": str(allocation.order_id or "")}
        allocation.save(update_fields=["target_level", "target_id", "target_snapshot"])


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0030_repair_control_tables"),
    ]

    operations = [
        migrations.AddField(
            model_name="financetask",
            name="company_entity_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="financetask",
            name="company_entity_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="paymentreceipt",
            name="company_entity_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="paymentreceipt",
            name="company_entity_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="paymentreceipt",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name="expense",
            name="name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="expense",
            name="company_entity_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="expense",
            name="company_entity_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="expense",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AddField(
            model_name="expenseallocation",
            name="target_level",
            field=models.CharField(choices=[("salesperson", "业务员"), ("customer", "客户"), ("order", "订单")], default="order", max_length=24),
        ),
        migrations.AddField(
            model_name="expenseallocation",
            name="target_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="expenseallocation",
            name="target_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AlterField(
            model_name="expenseallocation",
            name="order",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="expense_allocations", to="production_order_new_api.productionorder"),
        ),
        migrations.RunPython(populate_expense_allocation_targets, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="expenseallocation",
            name="uniq_expense_order_level",
        ),
        migrations.RemoveConstraint(
            model_name="expenseallocation",
            name="uniq_expense_order_product",
        ),
        migrations.AddConstraint(
            model_name="expenseallocation",
            constraint=models.UniqueConstraint(condition=models.Q(("order__isnull", False), ("product__isnull", True), ("target_level", "order")), fields=("expense", "order"), name="uniq_expense_order_level"),
        ),
        migrations.AddConstraint(
            model_name="expenseallocation",
            constraint=models.UniqueConstraint(condition=models.Q(("order__isnull", False), ("product__isnull", False), ("target_level", "order")), fields=("expense", "order", "product"), name="uniq_expense_order_product"),
        ),
        migrations.AddConstraint(
            model_name="expenseallocation",
            constraint=models.UniqueConstraint(condition=models.Q(("target_level__in", ["salesperson", "customer"])), fields=("expense", "target_level", "target_id"), name="uniq_expense_named_target"),
        ),
        migrations.AddConstraint(
            model_name="expenseallocation",
            constraint=models.CheckConstraint(condition=models.Q(models.Q(("order__isnull", False), ("target_level", "order")), models.Q(("order__isnull", True), ("product__isnull", True), ("target_level__in", ["salesperson", "customer"]), models.Q(("target_id", ""), _negated=True)), _connector="OR"), name="chk_expense_target_shape"),
        ),
        migrations.CreateModel(
            name="FinanceAttachment",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("owner_type", models.CharField(choices=[("finance_task", "财务任务"), ("payment_receipt", "到账记录"), ("expense", "费用记录")], max_length=32)),
                ("name", models.CharField(max_length=255)),
                ("stored_name", models.CharField(max_length=255, unique=True)),
                ("content_type", models.CharField(blank=True, default="", max_length=128)),
                ("size", models.PositiveBigIntegerField()),
                ("sha256", models.CharField(max_length=64)),
                ("uploaded_by_id", models.CharField(blank=True, default="", max_length=64)),
                ("uploaded_by", models.CharField(blank=True, default="", max_length=128)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                ("deleted_by", models.CharField(blank=True, default="", max_length=128)),
                ("expense", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="stored_attachments", to="production_order_new_api.expense")),
                ("finance_task", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="stored_attachments", to="production_order_new_api.financetask")),
                ("payment_receipt", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="stored_attachments", to="production_order_new_api.paymentreceipt")),
            ],
            options={
                "db_table": "production_finance_attachments",
                "ordering": ["uploaded_at", "id"],
            },
        ),
        migrations.AddIndex(
            model_name="financeattachment",
            index=models.Index(fields=["owner_type", "deleted_at"], name="idx_fin_attach_owner"),
        ),
        migrations.AddIndex(
            model_name="expense",
            index=models.Index(fields=["company_entity_id"], name="idx_expense_company"),
        ),
        migrations.AddConstraint(
            model_name="financeattachment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        ("expense__isnull", True),
                        ("finance_task__isnull", False),
                        ("owner_type", "finance_task"),
                        ("payment_receipt__isnull", True),
                    )
                    | models.Q(
                        ("expense__isnull", True),
                        ("finance_task__isnull", True),
                        ("owner_type", "payment_receipt"),
                        ("payment_receipt__isnull", False),
                    )
                    | models.Q(
                        ("expense__isnull", False),
                        ("finance_task__isnull", True),
                        ("owner_type", "expense"),
                        ("payment_receipt__isnull", True),
                    )
                ),
                name="chk_fin_attach_owner_exact",
            ),
        ),
    ]
