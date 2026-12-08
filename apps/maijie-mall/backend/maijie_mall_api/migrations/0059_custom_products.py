from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0058_opportunity_linked_crm_opportunity_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="is_custom_product",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="product",
            name="custom_origin_product",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="custom_copies",
                to="maijie_mall_api.product",
            ),
        ),
    ]
