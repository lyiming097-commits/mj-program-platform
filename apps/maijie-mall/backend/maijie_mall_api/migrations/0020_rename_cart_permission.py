from django.db import migrations


def rename_cart_permission(apps, _schema_editor):
    Permission = apps.get_model("maijie_mall_api", "Permission")
    Permission.objects.filter(code="cart.menu").update(name="购物车")


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0019_product_archive_parameters")]
    operations = [migrations.RunPython(rename_cart_permission, migrations.RunPython.noop)]
