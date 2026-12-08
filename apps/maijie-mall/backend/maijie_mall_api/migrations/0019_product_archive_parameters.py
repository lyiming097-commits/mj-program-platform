from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0018_price_driven_solution_quotes"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="archive_parameters",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
