from django.db import migrations, models


OLD_TRAFFIC_ATTRIBUTE = "流量商品"
COST_EFFECTIVE_ATTRIBUTE = "性价比王"
ECONOMY_ATTRIBUTE = "经济型商品"
NORMAL_ATTRIBUTE = "普通商品"


def rename_traffic_attribute(apps, _schema_editor):
    Commodity = apps.get_model("product_archive", "ProductArchiveCommodity")
    Commodity.objects.filter(
        commodity_attribute=OLD_TRAFFIC_ATTRIBUTE,
    ).update(commodity_attribute=COST_EFFECTIVE_ATTRIBUTE)


def restore_legacy_attributes(apps, _schema_editor):
    Commodity = apps.get_model("product_archive", "ProductArchiveCommodity")
    Commodity.objects.filter(
        commodity_attribute=COST_EFFECTIVE_ATTRIBUTE,
    ).update(commodity_attribute=OLD_TRAFFIC_ATTRIBUTE)
    Commodity.objects.filter(
        commodity_attribute=ECONOMY_ATTRIBUTE,
    ).update(commodity_attribute=NORMAL_ATTRIBUTE)


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0063_bom_price_change_notes"),
    ]

    operations = [
        migrations.RunPython(
            rename_traffic_attribute,
            restore_legacy_attributes,
        ),
        migrations.AlterField(
            model_name="productarchivecommodity",
            name="commodity_attribute",
            field=models.CharField(
                choices=[
                    ("经济型商品", "经济型商品"),
                    ("普通商品", "普通商品"),
                    ("推荐商品", "推荐商品"),
                    ("性价比王", "性价比王"),
                    ("明星商品", "明星商品"),
                ],
                db_index=True,
                default="普通商品",
                max_length=16,
            ),
        ),
    ]
