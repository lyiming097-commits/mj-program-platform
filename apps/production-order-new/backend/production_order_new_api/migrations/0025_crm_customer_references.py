# Generated manually for CRM customer references on operational records.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0024_productionorder_crm_customer"),
    ]

    operations = [
        migrations.AddField(
            model_name="financetask",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="financetask",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="financetask",
            index=models.Index(fields=["crm_customer_id"], name="idx_fin_task_crm_customer"),
        ),
        migrations.AddField(
            model_name="paymentreceipt",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="paymentreceipt",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="paymentreceipt",
            index=models.Index(fields=["crm_customer_id"], name="idx_receipt_crm_customer"),
        ),
        migrations.AddField(
            model_name="expense",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="expense",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="expense",
            index=models.Index(fields=["crm_customer_id"], name="idx_expense_crm_customer"),
        ),
        migrations.AddField(
            model_name="shipment",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="shipment",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="shipment",
            index=models.Index(fields=["crm_customer_id"], name="idx_shipment_crm_customer"),
        ),
    ]

