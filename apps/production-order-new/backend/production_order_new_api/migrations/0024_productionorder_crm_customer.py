# Generated manually for the CRM customer reference fields.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0023_alter_workshoptask_order_alter_workshoptask_product"),
    ]

    operations = [
        migrations.AddField(
            model_name="productionorder",
            name="crm_customer_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="productionorder",
            name="crm_customer_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddIndex(
            model_name="productionorder",
            index=models.Index(fields=["crm_customer_id"], name="idx_po_crm_customer"),
        ),
    ]
