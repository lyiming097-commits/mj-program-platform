# Generated manually for immutable contract seller/legal-entity snapshots.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0027_shipment_attribution_order_name_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="contract",
            name="signing_unit_profile",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
