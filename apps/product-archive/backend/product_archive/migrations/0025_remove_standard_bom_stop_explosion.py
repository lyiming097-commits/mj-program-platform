from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0024_remove_standard_bom_versions"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="productarchivestandardbomnode",
            name="stop_explosion",
        ),
    ]
