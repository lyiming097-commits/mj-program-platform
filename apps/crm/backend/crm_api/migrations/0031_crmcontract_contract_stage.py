from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0030_product_archive_identity"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmcontract",
            name="contract_stage",
            field=models.CharField(blank=True, db_index=True, default="", max_length=32),
        ),
    ]
