from django.db import migrations, models


def require_all_commodity_fields(apps, schema_editor):
    field_model = apps.get_model("product_archive", "ProductArchiveCommodityField")
    field_model.objects.filter(required=False).update(required=True)


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0043_commodity_management"),
    ]

    operations = [
        migrations.RunPython(require_all_commodity_fields, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="productarchivecommodityfield",
            constraint=models.CheckConstraint(
                condition=models.Q(required=True),
                name="ck_pa_commodity_field_required",
            ),
        ),
    ]
