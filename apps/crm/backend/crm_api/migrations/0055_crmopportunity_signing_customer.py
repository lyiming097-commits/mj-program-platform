from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0054_crmopportunity_contract_no"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="signing_customer",
            field=models.ForeignKey(
                blank=True,
                db_column="signing_customer_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="signing_opportunities",
                to="crm_api.crmcustomer",
            ),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="signing_customer_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
