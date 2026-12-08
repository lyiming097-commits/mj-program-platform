from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0060_bom_price_history"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebompricechange",
            name="change_note",
            field=models.TextField(blank=True, max_length=1000),
        ),
    ]
