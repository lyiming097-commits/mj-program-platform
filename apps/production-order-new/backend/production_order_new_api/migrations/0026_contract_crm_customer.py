# Generated manually for CRM customer identity on production contracts.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0025_crm_customer_references"),
    ]

    operations = [
        migrations.AddField(
            model_name="contract",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="contract",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="contract",
            index=models.Index(fields=["crm_customer_id"], name="idx_contract_crm_customer"),
        ),
    ]
