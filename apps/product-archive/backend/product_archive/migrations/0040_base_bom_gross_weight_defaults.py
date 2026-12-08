from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations


GROSS_WEIGHT_RATIO = Decimal("1.3")
WEIGHT_QUANTUM = Decimal("0.000001")
WEIGHT_MAX = Decimal("999999999999")
ABNORMAL_RATIO_MAX = Decimal("3")


def default_gross_weight(net_weight):
    gross_weight = (net_weight * GROSS_WEIGHT_RATIO).quantize(
        WEIGHT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    if gross_weight > WEIGHT_MAX:
        raise ValueError("derived gross weight is outside the model range")
    return gross_weight


def repair_base_bom_gross_weights(apps, schema_editor):
    Material = apps.get_model("product_archive", "ProductArchiveBaseBomMaterial")
    for material in Material.objects.all().iterator():
        if material.net_weight is None:
            continue

        replacement = None
        if material.gross_weight is None:
            replacement = default_gross_weight(material.net_weight)
        elif material.net_weight > 0 and (
            material.gross_weight / material.net_weight > ABNORMAL_RATIO_MAX
        ):
            # Repair only an unmistakable outlier; existing ordinary manual values stay intact.
            replacement = default_gross_weight(material.net_weight)

        if replacement is None or replacement == material.gross_weight:
            continue
        material.gross_weight = replacement
        material.updated_by = "system-gross-weight-repair"
        material.updated_by_name = "系统自动修复"
        material.save(update_fields=[
            "gross_weight",
            "updated_by",
            "updated_by_name",
            "updated_at",
        ])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0039_product_package_measurement_fields"),
    ]

    operations = [
        migrations.RunPython(repair_base_bom_gross_weights, migrations.RunPython.noop),
    ]
