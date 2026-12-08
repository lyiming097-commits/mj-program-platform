from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0057_sync_other_business_aggregates"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="order_time",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]
