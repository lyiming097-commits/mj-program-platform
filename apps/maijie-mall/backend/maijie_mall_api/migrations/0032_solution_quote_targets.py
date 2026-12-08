from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0031_opportunity_solution_amount"),
    ]

    operations = [
        migrations.AddField(
            model_name="solution",
            name="quote_targets",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
