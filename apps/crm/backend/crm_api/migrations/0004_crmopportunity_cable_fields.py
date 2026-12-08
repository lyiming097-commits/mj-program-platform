from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0003_initialize_configuration_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunity",
            name="cable_included",
            field=models.CharField(blank=True, default="", max_length=16),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="cable_participatable",
            field=models.CharField(blank=True, default="", max_length=16),
        ),
        migrations.AddField(
            model_name="crmopportunity",
            name="cable_not_participate_reason",
            field=models.TextField(blank=True, default=""),
        ),
    ]
