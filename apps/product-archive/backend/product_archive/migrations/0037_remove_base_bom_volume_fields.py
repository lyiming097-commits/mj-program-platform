from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0036_relational_product_categories"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="finished_volume",
        ),
        migrations.RemoveField(
            model_name="productarchivebasebommaterial",
            name="unit_volume",
        ),
    ]
