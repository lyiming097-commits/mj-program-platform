from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0033_crm_invoice_application"),
    ]

    operations = [
        migrations.AlterField(
            model_name="crmcontract",
            name="opportunity",
            field=models.ForeignKey(
                blank=True,
                db_column="opportunity_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="contracts",
                to="crm_api.crmopportunity",
            ),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="contract_source",
            field=models.CharField(blank=True, db_index=True, default="绑定商机", max_length=16),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="project_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="customer_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="customer_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="customer_business_info",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="customer_province",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="customer_city",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
    ]
