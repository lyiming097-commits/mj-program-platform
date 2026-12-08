from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0073_price_modification_workspace")]

    operations = [migrations.CreateModel(
        name="ProductArchivePriceRelease",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("product_domain", models.CharField(db_index=True, max_length=128)),
            ("published_by", models.CharField(max_length=128)),
            ("published_by_name", models.CharField(blank=True, max_length=128)),
            ("published_at", models.DateTimeField(auto_now_add=True)),
            ("products", models.JSONField(default=list)),
        ],
        options={"db_table": "product_archive_price_release", "ordering": ["-id"]},
    )]
