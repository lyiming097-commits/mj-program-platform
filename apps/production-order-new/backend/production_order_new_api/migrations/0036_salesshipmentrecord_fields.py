from django.core.validators import MinValueValidator
from django.db import migrations, models


def backfill_registrar(apps, schema_editor):
    shipment_model = apps.get_model("production_order_new_api", "SalesShipmentRecord")
    for row in shipment_model.objects.filter(registrar="").only(
        "id",
        "registrar",
        "created_by_name",
        "created_by_id",
    ).iterator():
        row.registrar = (row.created_by_name or row.created_by_id or "")[:128]
        if row.registrar:
            row.save(update_fields=["registrar"])


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0035_salesorderrecord_split_lock"),
    ]

    operations = [
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="actual_freight",
            field=models.DecimalField(
                decimal_places=2,
                default=0,
                max_digits=16,
                validators=[MinValueValidator(0)],
            ),
        ),
        migrations.AddField(
            model_name="salesshipmentrecord",
            name="registrar",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.RunPython(backfill_registrar, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="salesshipmentrecord",
            constraint=models.CheckConstraint(
                condition=models.Q(actual_freight__gte=0),
                name="chk_sales_ship_freight",
            ),
        ),
    ]
