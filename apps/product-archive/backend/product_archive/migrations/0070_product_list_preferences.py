from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0069_internal_product_create_request"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveProductListPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user_id", models.CharField(max_length=128, unique=True)),
                ("hidden_fields", models.JSONField(blank=True, default=list)),
            ],
            options={
                "db_table": "product_archive_product_list_preference",
                "ordering": ["user_id"],
            },
        ),
    ]
