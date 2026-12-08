from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0027_update_base_bom_choices"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="weight_kg",
        ),
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="volume_m3",
        ),
    ]
