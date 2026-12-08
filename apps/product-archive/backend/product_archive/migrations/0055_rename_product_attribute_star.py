from django.db import migrations, models


OLD_PRODUCT_ATTRIBUTE = "明细产品"
NEW_PRODUCT_ATTRIBUTE = "明星产品"
PRODUCT_ATTRIBUTE_FIELD = "productAttribute"


def _replace_payload_value(payload, value):
    if not isinstance(payload, dict):
        return {}, True
    next_payload = dict(payload)
    changed = next_payload.get(PRODUCT_ATTRIBUTE_FIELD) != value
    next_payload[PRODUCT_ATTRIBUTE_FIELD] = value
    return next_payload, changed


def forwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    for product in Product.objects.all().iterator():
        payload = dict(product.payload) if isinstance(product.payload, dict) else {}
        field_is_old = product.product_attribute == OLD_PRODUCT_ATTRIBUTE
        payload_is_old = payload.get(PRODUCT_ATTRIBUTE_FIELD) == OLD_PRODUCT_ATTRIBUTE
        if not field_is_old and not payload_is_old:
            continue
        next_payload, _ = _replace_payload_value(payload, NEW_PRODUCT_ATTRIBUTE)
        product.product_attribute = NEW_PRODUCT_ATTRIBUTE
        product.payload = next_payload
        product.save(update_fields=["product_attribute", "payload", "updated_at"])


def backwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    for product in Product.objects.all().iterator():
        payload = dict(product.payload) if isinstance(product.payload, dict) else {}
        field_is_new = product.product_attribute == NEW_PRODUCT_ATTRIBUTE
        payload_is_new = payload.get(PRODUCT_ATTRIBUTE_FIELD) == NEW_PRODUCT_ATTRIBUTE
        if not field_is_new and not payload_is_new:
            continue
        next_payload, _ = _replace_payload_value(payload, OLD_PRODUCT_ATTRIBUTE)
        product.product_attribute = OLD_PRODUCT_ATTRIBUTE
        product.payload = next_payload
        product.save(update_fields=["product_attribute", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0054_product_attribute_and_commodity_labels"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="productarchiveproduct",
            name="product_attribute",
            field=models.CharField(
                choices=[
                    ("普通产品", "普通产品"),
                    ("推荐产品", "推荐产品"),
                    ("流量产品", "流量产品"),
                    ("明星产品", "明星产品"),
                ],
                db_index=True,
                default="普通产品",
                max_length=16,
            ),
        ),
    ]
