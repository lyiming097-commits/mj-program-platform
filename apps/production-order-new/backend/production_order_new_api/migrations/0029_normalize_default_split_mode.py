from django.db import migrations, models


def normalize_legacy_none(apps, schema_editor):
    OrderProduct = apps.get_model("production_order_new_api", "OrderProduct")
    # The original HTML prototype used ``none`` to mean "不拆单".  Rows with
    # actual split children were already repaired by migration 0015; all
    # remaining legacy values therefore map to the explicit no-split state.
    OrderProduct.objects.filter(split_mode="none").update(split_mode="no_split")


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0028_contract_signing_unit_profile"),
    ]

    operations = [
        migrations.AlterField(
            model_name="orderproduct",
            name="split_mode",
            field=models.CharField(default="no_split", max_length=16),
        ),
        migrations.RunPython(normalize_legacy_none, migrations.RunPython.noop),
    ]
