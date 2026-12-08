from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0042_crmcontract_assigned_people_initialized"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmcontract",
            name="workflow_stage",
            field=models.CharField(blank=True, db_index=True, default="合同", max_length=16),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="contract_locked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="contract_locked_by",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="contract_locked_by_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="crmcontract",
            name="split_product_lines",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
