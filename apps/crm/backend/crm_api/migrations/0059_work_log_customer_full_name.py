from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0058_crmopportunity_order_time"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmworklogvisitdetail",
            name="customer_full_name",
            field=models.CharField(max_length=255, blank=True, default=""),
        ),
    ]
