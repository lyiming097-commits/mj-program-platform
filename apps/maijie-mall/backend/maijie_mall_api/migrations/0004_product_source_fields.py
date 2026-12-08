from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0003_role_assignment_rules")]

    operations = [
        migrations.AddField(
            model_name="product",
            name="source_product_id",
            field=models.BigIntegerField(blank=True, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="product",
            name="source_product_code",
            field=models.CharField(blank=True, db_index=True, max_length=128),
        ),
        migrations.AddField(
            model_name="product",
            name="source_updated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="source_synced_at",
            field=models.DateTimeField(blank=True, db_index=True, null=True),
        ),
    ]
