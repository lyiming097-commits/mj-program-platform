from django.db import migrations, models


def seed_configuration_revisions(apps, schema_editor):
    Revision = apps.get_model("product_archive", "ProductArchiveConfigurationRevision")
    Revision.objects.bulk_create([
        Revision(key="product-field-permissions", revision=1),
        Revision(key="categories", revision=1),
    ], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0010_product_integrity"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveConfigurationRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=64, unique=True)),
                ("revision", models.PositiveBigIntegerField(default=1)),
            ],
            options={"db_table": "product_archive_configuration_revision"},
        ),
        migrations.RunPython(seed_configuration_revisions, migrations.RunPython.noop),
    ]
