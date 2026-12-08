from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0020_solution_opportunity_owner"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="dealer_customer_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="dealer_customer_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="dealer_customer_province",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="dealer_customer_city",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
