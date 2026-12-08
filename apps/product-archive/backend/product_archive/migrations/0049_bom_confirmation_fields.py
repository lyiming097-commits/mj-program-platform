from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0048_unify_product_bom_source"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="drawing_confirmed",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="drawing_confirmed_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="drawing_confirmed_by",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="drawing_confirmed_by_name",
            field=models.CharField(blank=True, max_length=128),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_sample_confirmed",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_sample_confirmed_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_sample_confirmed_by",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AddField(
            model_name="productarchivebasebommaterial",
            name="workshop_sample_confirmed_by_name",
            field=models.CharField(blank=True, max_length=128),
        ),
    ]
