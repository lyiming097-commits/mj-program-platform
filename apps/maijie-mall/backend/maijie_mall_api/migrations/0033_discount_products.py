from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0032_solution_quote_targets"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="is_discount",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddField(
            model_name="product",
            name="discount_source_product",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="discount_copies",
                to="maijie_mall_api.product",
            ),
        ),
    ]
