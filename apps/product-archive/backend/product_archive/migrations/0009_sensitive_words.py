from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0008_domain_field_config"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveSensitiveWord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("word", models.CharField(max_length=255, unique=True)),
                ("normalized_word", models.CharField(db_index=True, max_length=255, unique=True)),
                ("created_by", models.CharField(blank=True, max_length=64)),
                ("updated_by", models.CharField(blank=True, max_length=64)),
                ("payload", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "db_table": "product_archive_sensitive_word",
                "ordering": ["word", "id"],
            },
        ),
    ]
