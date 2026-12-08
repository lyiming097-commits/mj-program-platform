from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0044_cleanup_empty_solution_workspaces"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="has_debugging_fee",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="product",
            name="debugging_fee",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="has_installation_fee",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="product",
            name="installation_fee",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
