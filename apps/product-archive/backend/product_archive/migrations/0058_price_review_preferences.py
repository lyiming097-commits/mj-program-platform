from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0057_salesperson_price_tier"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchivePriceReviewPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user_id", models.CharField(max_length=128, unique=True)),
                ("hidden_fields", models.JSONField(blank=True, default=list)),
            ],
            options={
                "db_table": "product_archive_price_review_preference",
                "ordering": ["user_id"],
            },
        ),
    ]
